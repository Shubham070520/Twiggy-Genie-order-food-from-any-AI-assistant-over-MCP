"""A scripted chat model, so Genie's rules can be tested without a real model."""

import json
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from typing import Any

from twiggy.agent.model import ModelError, Reply, ToolCall, Usage

Step = Reply | ModelError | Callable[[list[dict[str, Any]]], Reply]


def say(text: str) -> Reply:
    return Reply(text=text, usage=Usage(10, 5))


def use(*calls: tuple[str, dict[str, Any]], text: str = "") -> Reply:
    return Reply(
        text=text,
        tool_calls=[
            ToolCall(f"call_{name}_{i}", name, json.dumps(arguments))
            for i, (name, arguments) in enumerate(calls)
        ],
        usage=Usage(10, 5),
    )


def last_result(messages: list[dict[str, Any]], tool: str) -> Any:
    """The output of the most recent call to a tool, as the model saw it."""
    ids = {
        call["id"]
        for message in messages
        if message["role"] == "assistant"
        for call in message.get("tool_calls") or []
        if call["function"]["name"] == tool
    }
    for message in reversed(messages):
        if message["role"] == "tool" and message["tool_call_id"] in ids:
            return json.loads(message["content"])
    raise AssertionError(f"{tool} was not called")


@dataclass
class ScriptedModel:
    """Plays its steps in order, one per model call, and records what it was offered."""

    steps: list[Step]
    name: str = "scripted"
    calls: list[tuple[list[dict[str, Any]], list[str]]] = field(default_factory=list)

    def then(self, *steps: Step) -> None:
        self.steps.extend(steps)

    def offered(self, call: int = -1) -> list[str]:
        return self.calls[call][1]

    async def stream(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> AsyncIterator[str | Reply]:
        self.calls.append((list(messages), [t["function"]["name"] for t in tools]))
        if not self.steps:
            raise AssertionError("the model was called more often than scripted")
        step = self.steps.pop(0)
        if isinstance(step, ModelError):
            raise step
        reply = step(messages) if callable(step) else step
        if reply.text:
            half = len(reply.text) // 2
            yield reply.text[:half]
            yield reply.text[half:]
        yield reply
