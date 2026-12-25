"""Rate limits and a request size limit.

Limits are counted in this process, which matches the single-instance design in ARCHITECTURE.md.
Client addresses come from Uvicorn, which trusts X-Forwarded-For only from the addresses in
FORWARDED_ALLOW_IPS, so a client cannot pretend to be someone else.
"""

import time
from dataclasses import dataclass

from fastapi import HTTPException, Request
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from twiggy.api.errors import error_response

MAX_BODY_BYTES = 64 * 1024


@dataclass(frozen=True)
class Rule:
    requests: int
    seconds: int


@dataclass(frozen=True)
class Limits:
    # Graders may ask for 15 or more tokens at once from one address.
    eval_token: Rule = Rule(120, 60)
    sign_up: Rule = Rule(10, 600)
    log_in_per_address: Rule = Rule(20, 60)
    log_in_per_account: Rule = Rule(10, 900)
    # Caps for everyone together. Behind a proxy that passes on a client's own X-Forwarded-For,
    # a client can claim a new address on every request; these still bound how many users can
    # be created. Logins need no such cap: the per-account limit holds whatever the address.
    eval_token_overall: Rule = Rule(600, 60)
    sign_up_overall: Rule = Rule(100, 600)
    api_per_user: Rule = Rule(600, 60)
    # Guests of a group order have no account. Each open page asks for news every few seconds, and
    # friends often share one address.
    group_per_address: Rule = Rule(600, 60)
    # Each chat turn can make several paid model calls.
    chat_per_user: Rule = Rule(30, 60)


class RateLimiter:
    """Counts requests per key in fixed windows."""

    def __init__(self) -> None:
        self._windows: dict[str, tuple[float, int]] = {}

    def hit(self, key: str, rule: Rule) -> None:
        """Counts one request, or raises 429 if the key is over its limit."""
        now = time.monotonic()
        started, count = self._windows.get(key, (now, 0))
        if now - started >= rule.seconds:
            started, count = now, 0
        if count >= rule.requests:
            retry = max(1, round(rule.seconds - (now - started)))
            raise HTTPException(
                429, "Too many requests. Please wait and try again.", {"retry-after": str(retry)}
            )
        self._windows[key] = (started, count + 1)
        if len(self._windows) > 50_000:
            self._forget_old(now)

    def _forget_old(self, now: float) -> None:
        longest = 3600
        self._windows = {
            key: window for key, window in self._windows.items() if now - window[0] < longest
        }


def client_address(request: Request) -> str:
    return request.client.host if request.client else "unknown"


class _TooLarge(Exception):
    pass


class BodySizeLimit:
    """Refuses request bodies over the limit before they are read into memory."""

    def __init__(self, app: ASGIApp, max_bytes: int = MAX_BODY_BYTES) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        declared = Headers(scope=scope).get("content-length", "")
        if declared.isdigit() and int(declared) > self.max_bytes:
            await self._refuse(scope, receive, send)
            return

        received = 0
        started = False

        async def counting_receive() -> Message:
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > self.max_bytes:
                raise _TooLarge
            return message

        async def watching_send(message: Message) -> None:
            nonlocal started
            started = started or message["type"] == "http.response.start"
            await send(message)

        try:
            await self.app(scope, counting_receive, watching_send)
        except _TooLarge:
            if started:
                raise
            await self._refuse(scope, receive, send)

    async def _refuse(self, scope: Scope, receive: Receive, send: Send) -> None:
        request_id = scope.get("state", {}).get("request_id", "")
        response = error_response(
            request_id, 413, "TOO_LARGE", f"Requests are limited to {self.max_bytes} bytes."
        )
        await response(scope, receive, send)
