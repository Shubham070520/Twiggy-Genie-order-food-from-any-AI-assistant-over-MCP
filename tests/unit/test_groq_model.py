"""Groq rate limits: short ones are waited out, long ones fail at once, and 413 counts as one."""

from typing import Any

import httpx2
import pytest
from openai import APIStatusError, RateLimitError

from twiggy.agent.model import (
    RATE_LIMIT_ATTEMPTS,
    RATE_LIMIT_MAX_WAIT,
    RATE_LIMITED,
    TOOL_MISTAKE,
    GroqModel,
    ModelError,
    Reply,
    rate_limit_wait,
)

URL = "https://api.groq.com/openai/v1/chat/completions"


def limited(status: int = 429, retry_after: str | None = "2", code: str = "") -> APIStatusError:
    headers = {"retry-after": retry_after} if retry_after is not None else {}
    response = httpx2.Response(status, headers=headers, request=httpx2.Request("POST", URL))
    # The client hands over the body's "error" object, which is where Groq puts the code.
    body = {"code": code} if code else None
    if status == 429:
        return RateLimitError("slow down", response=response, body=body)
    return APIStatusError("too large", response=response, body=body)


class EmptyStream:
    def __aiter__(self) -> "EmptyStream":
        return self

    async def __anext__(self) -> Any:
        raise StopAsyncIteration


def model_failing(errors: list[APIStatusError]) -> tuple[GroqModel, list[float], list[int]]:
    """A model whose first requests raise these errors, then succeed with an empty answer."""
    waits: list[float] = []
    calls: list[int] = []

    async def sleep(seconds: float) -> None:
        waits.append(seconds)

    model = GroqModel("key", "some-model", sleep=sleep)

    async def create(**_kwargs: Any) -> EmptyStream:
        calls.append(1)
        if errors:
            raise errors.pop(0)
        return EmptyStream()

    model._client.chat.completions.create = create  # type: ignore[method-assign,assignment]
    return model, waits, calls


async def answer(model: GroqModel) -> list[str | Reply]:
    return [piece async for piece in model.stream([{"role": "user", "content": "hi"}], [])]


def test_short_limits_are_waited_out_and_long_ones_are_not() -> None:
    assert rate_limit_wait(limited(retry_after="3")) == 3
    assert rate_limit_wait(limited(retry_after=None)) is not None
    assert rate_limit_wait(limited(retry_after="84600")) is None  # A daily limit.
    assert rate_limit_wait(limited(413, code="rate_limit_exceeded")) == 2
    assert rate_limit_wait(limited(413, code="something_else")) is None
    assert rate_limit_wait(limited(500)) is None


async def test_a_short_rate_limit_is_retried_after_the_wait() -> None:
    model, waits, calls = model_failing(
        [limited(retry_after="2"), limited(413, "1.5", code="rate_limit_exceeded")]
    )
    pieces = await answer(model)
    assert isinstance(pieces[-1], Reply)
    assert waits == [2, 1.5]
    assert len(calls) == 3


async def test_a_long_or_repeated_rate_limit_is_reported_as_busy() -> None:
    model, waits, _ = model_failing([limited(retry_after="3600")])
    with pytest.raises(ModelError) as error:
        await answer(model)
    assert error.value.code == RATE_LIMITED
    assert waits == []

    model, waits, calls = model_failing([limited() for _ in range(RATE_LIMIT_ATTEMPTS)])
    with pytest.raises(ModelError) as error:
        await answer(model)
    assert error.value.code == RATE_LIMITED
    assert len(calls) == RATE_LIMIT_ATTEMPTS


async def test_a_step_waits_out_a_full_minute_but_no_longer() -> None:
    # Several waits in a row, as when each step needs most of the per-minute token limit.
    model, waits, _ = model_failing([limited(retry_after="18") for _ in range(3)])
    assert isinstance((await answer(model))[-1], Reply)
    assert waits == [18, 18, 18]

    model, waits, _ = model_failing([limited(retry_after="25") for _ in range(3)])
    with pytest.raises(ModelError):
        await answer(model)
    assert sum(waits) == 50 <= RATE_LIMIT_MAX_WAIT


async def test_a_request_too_large_for_the_limit_is_busy_not_unreachable() -> None:
    errors = [limited(413, retry_after="3600", code="rate_limit_exceeded")]
    model, _, _ = model_failing(errors)
    with pytest.raises(ModelError) as error:
        await answer(model)
    assert error.value.code == RATE_LIMITED


def tool(name: str, **properties: Any) -> dict[str, Any]:
    parameters = {"type": "object", "properties": properties}
    return {"type": "function", "function": {"name": name, "parameters": parameters}}


TOOLS = [tool("preview_order"), tool("add_to_cart", dish_id={"type": "string"})]


def rejected(generation: str) -> APIStatusError:
    response = httpx2.Response(400, request=httpx2.Request("POST", URL))
    body = {"code": "tool_use_failed", "failed_generation": generation}
    return APIStatusError("bad call", response=response, body=body)


async def test_a_badly_written_call_without_arguments_is_repaired() -> None:
    # As Groq reported it on 25 December 2026.
    model, _, calls = model_failing([rejected('{"name": "preview_order", "arguments": {""}"}')])
    pieces = [p async for p in model.stream([], TOOLS)]
    assert len(calls) == 1
    reply = pieces[-1]
    assert isinstance(reply, Reply)
    assert [(c.name, c.arguments) for c in reply.tool_calls] == [("preview_order", "{}")]


@pytest.mark.parametrize(
    "generation",
    [
        '{"name": "add_to_cart", "arguments": {"dish_id"}}',  # Its arguments matter.
        '{"name": "place_order", "arguments": {""}}',  # Not offered: nobody has said yes.
        '{"name": "preview_order", "arguments": {""}} {"name": "add_to_cart"}',
        "",
    ],
)
async def test_other_bad_calls_are_not_guessed_at(generation: str) -> None:
    model, _, _ = model_failing([rejected(generation)])
    with pytest.raises(ModelError) as error:
        _ = [p async for p in model.stream([], TOOLS)]
    assert error.value.code == TOOL_MISTAKE
