"""The chat model behind Genie: Groq in production, a scripted fake in tests.

Groq offers an OpenAI-compatible API, so the OpenAI client is used with Groq's address.
"""

import asyncio
import json
import re
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Protocol
from uuid import uuid4

import structlog
from openai import APITimeoutError, AsyncOpenAI, OpenAIError, RateLimitError

log = structlog.get_logger()
GROQ_URL = "https://api.groq.com/openai/v1"
TOOL_MISTAKE = "MODEL_TOOL_ERROR"
RATE_LIMITED = "MODEL_RATE_LIMITED"
RATE_LIMITED_MESSAGE = "The model is busy right now. Please try again shortly."
# Seconds one step may spend waiting in all. Groq's token limit is per minute, so a minute is
# always enough for it. A longer wait, such as for a daily limit, fails at once.
RATE_LIMIT_MAX_WAIT = 60.0
RATE_LIMIT_DEFAULT_WAIT = 5.0  # When the provider does not say how long.
RATE_LIMIT_ATTEMPTS = 8  # Including the first, in case the waits given are very short.


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: str  # JSON text, as the model wrote it


@dataclass
class Usage:
    prompt_tokens: int | None = None
    completion_tokens: int | None = None

    def add(self, other: "Usage") -> None:
        self.prompt_tokens = _plus(self.prompt_tokens, other.prompt_tokens)
        self.completion_tokens = _plus(self.completion_tokens, other.completion_tokens)


def _plus(first: int | None, second: int | None) -> int | None:
    if first is None:
        return second
    return first if second is None else first + second


@dataclass
class Reply:
    """One model step: the text it wrote and the tools it asked for."""

    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list[ToolCall])
    usage: Usage = field(default_factory=Usage)


class ModelError(Exception):
    """The model could not answer. The message is safe to show to the user."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class ChatModel(Protocol):
    name: str

    def stream(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> AsyncIterator[str | Reply]:
        """Yields pieces of text as they arrive, then the complete Reply last."""
        ...


def is_rate_limited(error: OpenAIError) -> bool:
    """Groq answers 429 when a limit is used up, and 413 with code rate_limit_exceeded when one
    request would not fit in what is left of the per-minute token limit."""
    return isinstance(error, RateLimitError) or (
        getattr(error, "status_code", None) == 413
        and getattr(error, "code", None) == "rate_limit_exceeded"
    )


def rate_limit_wait(error: OpenAIError) -> float | None:
    """Seconds to wait before asking again, for a short rate limit; None otherwise."""
    if not is_rate_limited(error):
        return None
    response = getattr(error, "response", None)
    header = response.headers.get("retry-after") if response is not None else None
    try:
        seconds = float(header) if header is not None else RATE_LIMIT_DEFAULT_WAIT
    except ValueError:
        seconds = RATE_LIMIT_DEFAULT_WAIT
    return seconds if seconds <= RATE_LIMIT_MAX_WAIT else None


class GroqModel:
    def __init__(
        self,
        api_key: str,
        model: str,
        timeout_seconds: float = 60,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.name = model
        # Retries are done here, so short rate limits are waited out and long ones are not.
        self._client = AsyncOpenAI(
            api_key=api_key, base_url=GROQ_URL, timeout=timeout_seconds, max_retries=0
        )
        self._sleep = sleep

    async def _open(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> Any:
        """Starts a streamed answer, waiting out short rate limits. Nothing is sent before."""
        waited = 0.0
        for attempt in range(1, RATE_LIMIT_ATTEMPTS + 1):
            try:
                # The messages and tools are plain dicts in the documented shape.
                return await self._client.chat.completions.create(  # type: ignore[call-overload]
                    model=self.name,
                    messages=messages,
                    tools=tools,
                    stream=True,
                    stream_options={"include_usage": True},
                    max_tokens=1500,
                )
            except OpenAIError as error:
                wait = rate_limit_wait(error)
                if wait is None or waited + wait > RATE_LIMIT_MAX_WAIT:
                    raise
                if attempt == RATE_LIMIT_ATTEMPTS:
                    raise
                waited += wait
                log.info("model rate limited; waiting", seconds=wait, attempt=attempt)
                await self._sleep(wait)
        raise AssertionError("unreachable")

    async def stream(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> AsyncIterator[str | Reply]:
        reply = Reply()
        calls: dict[int, dict[str, str]] = {}
        try:
            chunks = await self._open(messages, tools)
            async for chunk in chunks:
                found = _usage(chunk)
                if found is not None:
                    reply.usage = found
                for choice in chunk.choices:
                    if choice.delta.content:
                        reply.text += choice.delta.content
                        yield choice.delta.content
                    for delta in choice.delta.tool_calls or ():
                        call = calls.setdefault(delta.index, {"id": "", "name": "", "args": ""})
                        call["id"] = delta.id or call["id"]
                        if delta.function:
                            call["name"] += delta.function.name or ""
                            call["args"] += delta.function.arguments or ""
        except APITimeoutError as error:
            raise ModelError("MODEL_TIMEOUT", "The model took too long to answer.") from error
        except OpenAIError as error:
            if is_rate_limited(error):
                raise ModelError(RATE_LIMITED, RATE_LIMITED_MESSAGE) from error
            repaired = _repaired_call(error, tools)
            if repaired is not None:
                log.info("model tool call repaired", tool=repaired.name)
                reply.tool_calls = [repaired]
                yield reply
                return
            # Only the error's kind is logged: its message can quote the conversation.
            code = getattr(error, "code", None)
            log.error(
                "model request failed",
                error=type(error).__name__,
                status=getattr(error, "status_code", None),
                code=code,
            )
            if code == "tool_use_failed":
                # Groq rejects a tool call the model wrote badly. Asking again usually works.
                raise ModelError(
                    TOOL_MISTAKE, "The model made a mistake calling a tool."
                ) from error
            raise ModelError("MODEL_UNAVAILABLE", "The model could not be reached.") from error
        reply.tool_calls = [
            ToolCall(call["id"] or f"call_{index}", call["name"], call["args"] or "{}")
            for index, call in sorted(calls.items())
        ]
        yield reply


def _repaired_call(error: OpenAIError, tools: list[dict[str, Any]]) -> ToolCall | None:
    """The call Groq rejected, if it was one call to a tool that takes no arguments.

    The model sometimes writes `{""}` as the arguments of such a tool. There is nothing to lose by
    leaving them out, while asking again costs a whole step and can fail the same way.
    """
    body = getattr(error, "body", None)
    if not isinstance(body, dict) or body.get("code") != "tool_use_failed":
        return None
    names = re.findall(r'"name"\s*:\s*"(\w+)"', str(body.get("failed_generation") or ""))
    for tool in tools:
        function = tool["function"]
        if names == [function["name"]] and not function["parameters"].get("properties"):
            return ToolCall(f"call_{uuid4().hex}", function["name"], "{}")
    return None


def _usage(chunk: Any) -> Usage | None:
    """Token counts from the last chunk: the standard field, or Groq's own x_groq field."""
    if chunk.usage is not None:
        return Usage(chunk.usage.prompt_tokens, chunk.usage.completion_tokens)
    groq = (chunk.model_extra or {}).get("x_groq")
    usage = groq.get("usage") if isinstance(groq, dict) else None
    if isinstance(usage, dict):
        return Usage(usage.get("prompt_tokens"), usage.get("completion_tokens"))
    return None


def parse_arguments(text: str) -> dict[str, Any] | None:
    """The model's arguments as a JSON object, or None if they are not one."""
    try:
        value = json.loads(text or "{}")
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, dict) else None
