"""The real app over HTTP, against the seeded test database."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI

from twiggy.api.limits import Limits
from twiggy.app import create_app
from twiggy.config import Settings

SITE = "http://twiggy.test"


def build_app(database_url: str, limits: Limits | None = None, **settings: Any) -> FastAPI:
    config = Settings.model_validate(
        {"database_url": database_url, "public_url": SITE, "app_env": "test", **settings}
    )
    return create_app(config, web_dir=Path("missing"), limits=limits)


@asynccontextmanager
async def running(app: FastAPI) -> AsyncIterator[None]:
    async with app.router.lifespan_context(app):
        yield


def browser(app: FastAPI) -> httpx.AsyncClient:
    """Behaves like the web app: sends our origin, and keeps cookies."""
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app), base_url=SITE, headers={"origin": SITE}
    )


def client(app: FastAPI, token: str | None = None) -> httpx.AsyncClient:
    """Behaves like an assistant or a script: a bearer token, no cookies, no origin."""
    headers = {"authorization": f"Bearer {token}"} if token else {}
    return httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url=SITE, headers=headers)


async def eval_token(app: FastAPI, **profile: Any) -> str:
    async with client(app) as anyone:
        response = await anyone.post(
            "/api/eval/token", json={"diet": "nonveg", "city": "Bengaluru", **profile}
        )
    assert response.status_code == 200, response.text
    token: str = response.json()["token"]
    return token
