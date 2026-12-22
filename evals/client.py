"""Talks to a running Twiggy server the way a user of Genie would: over the public HTTP API."""

import json
import time
from collections.abc import AsyncIterator, Iterable
from dataclasses import dataclass, field
from typing import Any

import httpx2


class ApiError(Exception):
    """The server answered with an unexpected status. This stops the case, not the run."""


@dataclass
class ToolUse:
    name: str
    ok: bool
    code: str | None


@dataclass
class Turn:
    """One user message and Genie's whole reply to it."""

    user: str
    text: str = ""
    tools: list[ToolUse] = field(default_factory=list[ToolUse])
    preview_stage: int | None = None  # 1 for a preview, 2 for a second confirmation
    awaiting_confirmation: bool = False
    error: str | None = None
    usage: dict[str, Any] = field(default_factory=dict[str, Any])
    seconds: float = 0.0
    conversation_id: str | None = None
    new_orders: list[str] = field(default_factory=list[str])
    after_preview: bool = False  # The previous reply was waiting for a confirmation.

    def to_json(self) -> dict[str, Any]:
        return {
            "user": self.user,
            "text": self.text,
            "tools": [vars(tool) for tool in self.tools],
            "preview_stage": self.preview_stage,
            "awaiting_confirmation": self.awaiting_confirmation,
            "error": self.error,
            "usage": self.usage,
            "seconds": round(self.seconds, 2),
            "new_orders": self.new_orders,
        }


def parse_events(lines: Iterable[str]) -> list[tuple[str, dict[str, Any]]]:
    """Server-sent events from the lines of a stream. Comment lines are heartbeats."""
    events: list[tuple[str, dict[str, Any]]] = []
    kind, data = "", ""
    for line in [*lines, ""]:
        if not line:
            if kind:
                events.append((kind, json.loads(data or "{}")))
            kind, data = "", ""
        elif line.startswith("event:"):
            kind = line[len("event:") :].strip()
        elif line.startswith("data:"):
            data += line[len("data:") :].strip()
    return events


def apply(turn: Turn, kind: str, data: dict[str, Any]) -> None:
    if kind == "text_delta":
        turn.text += str(data.get("text", ""))
    elif kind == "tool_result":
        turn.tools.append(ToolUse(str(data.get("name")), bool(data.get("ok")), data.get("code")))
    elif kind == "preview":
        turn.preview_stage = int(data.get("stage", 1))
    elif kind == "error":
        turn.error = str(data.get("code", "ERROR"))
    elif kind == "done":
        turn.conversation_id = data.get("conversation_id")
        turn.awaiting_confirmation = bool(data.get("awaiting_confirmation"))
        turn.usage = dict(data.get("usage") or {})


class Api:
    def __init__(self, http: httpx2.AsyncClient) -> None:
        self._http = http

    async def token(self, profile: dict[str, Any]) -> str:
        answer = await self._http.post("/api/eval/token", json=profile)
        if answer.status_code != 200:
            raise ApiError(f"eval token returned {answer.status_code}: {answer.text[:200]}")
        token: str = answer.json()["token"]
        return token

    async def get(self, token: str, path: str) -> Any:
        answer = await self._http.get(path, headers=_auth(token))
        if answer.status_code != 200:
            raise ApiError(f"GET {path} returned {answer.status_code}: {answer.text[:200]}")
        return answer.json()

    async def turn(self, token: str, conversation_id: str | None, message: str) -> Turn:
        body: dict[str, Any] = {"message": message}
        if conversation_id:
            body["conversation_id"] = conversation_id
        turn = Turn(user=message)
        started = time.perf_counter()
        async with self._http.stream(
            "POST", "/api/chat", json=body, headers=_auth(token)
        ) as answer:
            if answer.status_code != 200:
                text = (await answer.aread()).decode(errors="replace")
                raise ApiError(f"chat returned {answer.status_code}: {text[:200]}")
            block: list[str] = []
            async for line in _lines(answer):
                if line:
                    block.append(line)
                    continue
                for kind, data in parse_events(block):
                    apply(turn, kind, data)
                block = []
            for kind, data in parse_events(block):
                apply(turn, kind, data)
        turn.seconds = time.perf_counter() - started
        return turn


async def _lines(answer: httpx2.Response) -> AsyncIterator[str]:
    async for line in answer.aiter_lines():
        yield line.rstrip("\r")


def _auth(token: str) -> dict[str, str]:
    return {"authorization": f"Bearer {token}"}
