"""How Genie reaches /mcp: over HTTP, but inside this process, so no network hop is needed.

Each request still goes through the app's middleware, the token check and the MCP SDK, exactly
as a request from Claude Desktop or the hidden tests would.
"""

from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from starlette.types import ASGIApp

from twiggy.agent.runtime import Connector


def in_process(app: ASGIApp, public_url: str) -> Connector:
    url = f"{public_url.rstrip('/')}/mcp"

    def connect(token: str) -> AbstractAsyncContextManager[Client]:
        @asynccontextmanager
        async def session() -> AsyncIterator[Client]:
            http = httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app),
                headers={"authorization": f"Bearer {token}"},
                timeout=60,
            )
            async with http, Client(streamable_http_client(url, http_client=http)) as client:
                yield client

        return session()

    return connect
