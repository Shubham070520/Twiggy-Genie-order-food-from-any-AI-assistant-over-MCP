"""Serves the MCP tools over stateless Streamable HTTP, behind bearer token authentication.

Each request is checked on its own and the user is set for that request only, so nothing about
one caller can leak into another's request, and a restart breaks no client.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import HTTPException
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from starlette.datastructures import Headers
from starlette.types import Receive, Scope, Send

from twiggy.api.errors import error_response
from twiggy.api.limits import Limits, RateLimiter
from twiggy.domain import accounts
from twiggy.domain.shop import Shop
from twiggy.mcp.tools import build_server, current_user

UNAUTHENTICATED = "Send a valid Twiggy token as 'Authorization: Bearer <token>'."


class MCPEndpoint:
    """An ASGI app for /mcp. Enter `running()` in the app's lifespan before serving."""

    def __init__(self, shop: Shop, limiter: RateLimiter, limits: Limits) -> None:
        self._shop = shop
        self._limiter = limiter
        self._limits = limits
        server = build_server(shop)
        # Builds the SDK's session manager; the Starlette app it returns is not needed.
        server.streamable_http_app(
            stateless_http=True,
            json_response=True,
            # Bearer tokens already stop DNS rebinding: a page cannot read or guess them.
            transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
        )
        self._sessions: StreamableHTTPSessionManager = server.session_manager

    @asynccontextmanager
    async def running(self) -> AsyncIterator[None]:
        async with self._sessions.run():
            yield

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        request_id = scope.get("state", {}).get("request_id", "")
        header = Headers(scope=scope).get("authorization", "")
        scheme, _, raw = header.partition(" ")
        found = None
        if scheme.lower() == "bearer" and raw.strip():
            found = await accounts.authenticate(self._shop.engine, raw.strip())
        if found is None:
            # The same answer for every failure, so it reveals nothing about the token.
            response = error_response(
                request_id, 401, "UNAUTHENTICATED", UNAUTHENTICATED, {"www-authenticate": "Bearer"}
            )
            await response(scope, receive, send)
            return
        user_id = found[0]
        try:
            self._limiter.hit(f"user:{user_id}", self._limits.api_per_user)
        except HTTPException as error:
            response = error_response(
                request_id, 429, "RATE_LIMITED", str(error.detail), dict(error.headers or {})
            )
            await response(scope, receive, send)
            return
        token = current_user.set(user_id)
        try:
            await self._sessions.handle_request(scope, receive, send)
        finally:
            current_user.reset(token)
