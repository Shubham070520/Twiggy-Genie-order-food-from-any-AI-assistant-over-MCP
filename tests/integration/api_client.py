"""The real app over HTTP, against the seeded test database."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx
import httpx2
from fastapi import FastAPI
from mcp import Client
from mcp.client.client import ConnectMode
from mcp.client.streamable_http import streamable_http_client

from twiggy.agent.model import ChatModel
from twiggy.api.limits import Limits
from twiggy.app import create_app
from twiggy.config import Settings

SITE = "http://twiggy.test"


def build_app(
    database_url: str,
    limits: Limits | None = None,
    chat_model: ChatModel | None = None,
    **settings: Any,
) -> FastAPI:
    # The developer's .env is not read, so its chat key cannot change what a test sees.
    values = {"database_url": database_url, "public_url": SITE, "app_env": "test", **settings}
    config = Settings(_env_file=None, **values)
    return create_app(config, web_dir=Path("missing"), limits=limits, chat_model=chat_model)


@asynccontextmanager
async def running(app: FastAPI) -> AsyncIterator[None]:
    # The lifespan runs in a task of its own, as under a real server. The MCP SDK's task group
    # must be closed by the task that opened it, and pytest may tear fixtures down in another.
    started, stop = asyncio.Event(), asyncio.Event()

    async def serve() -> None:
        async with app.router.lifespan_context(app):
            started.set()
            await stop.wait()

    task = asyncio.create_task(serve())
    waiter = asyncio.create_task(started.wait())
    await asyncio.wait({task, waiter}, return_when=asyncio.FIRST_COMPLETED)
    if task.done():
        waiter.cancel()
        task.result()  # Startup failed: raise its error.
    try:
        yield
    finally:
        stop.set()
        await task


def browser(app: FastAPI) -> httpx.AsyncClient:
    """Behaves like the web app: sends our origin, and keeps cookies."""
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app), base_url=SITE, headers={"origin": SITE}
    )


def client(app: FastAPI, token: str | None = None) -> httpx.AsyncClient:
    """Behaves like an assistant or a script: a bearer token, no cookies, no origin."""
    headers = {"authorization": f"Bearer {token}"} if token else {}
    return httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url=SITE, headers=headers)


@asynccontextmanager
async def mcp_client(
    app: FastAPI, token: str | None, mode: ConnectMode = "auto"
) -> AsyncIterator[Client]:
    """The official SDK client, talking to /mcp over HTTP with a bearer token."""
    headers = {"authorization": f"Bearer {token}"} if token else {}
    http = httpx2.AsyncClient(transport=httpx2.ASGITransport(app), headers=headers)
    async with (
        http,
        Client(streamable_http_client(f"{SITE}/mcp", http_client=http), mode=mode) as mcp,
    ):
        yield mcp


async def eval_token(app: FastAPI, **profile: Any) -> str:
    async with client(app) as anyone:
        response = await anyone.post(
            "/api/eval/token", json={"diet": "nonveg", "city": "Bengaluru", **profile}
        )
    assert response.status_code == 200, response.text
    token: str = response.json()["token"]
    return token
