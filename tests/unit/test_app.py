import io
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from pydantic import BaseModel

from twiggy.app import create_app
from twiggy.config import Settings
from twiggy.logs import configure_logging


async def database_up() -> None: ...


async def database_down() -> None:
    raise ConnectionError("cannot reach user=admin host=10.0.0.5")


def build(
    check: Callable[[], Awaitable[None]] = database_up, web_dir: Path = Path("missing")
) -> FastAPI:
    settings = Settings.model_validate(
        {"database_url": "postgresql://u:p@localhost/x", "public_url": "http://localhost"}
    )
    return create_app(settings, check_database=check, web_dir=web_dir)


def client_for(app: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://test")


@pytest.fixture
async def client() -> AsyncIterator[httpx.AsyncClient]:
    async with client_for(build()) as client:
        yield client


@pytest.fixture(autouse=True)
def logs() -> io.StringIO:
    stream = io.StringIO()
    configure_logging("info", stream)
    return stream


async def test_health_is_ok_when_the_database_answers(client: httpx.AsyncClient) -> None:
    response = await client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "up"}


async def test_cfg_05_health_fails_without_details(logs: io.StringIO) -> None:
    async with client_for(build(database_down)) as client:
        response = await client.get("/healthz")
    assert response.status_code == 503
    assert response.json() == {"status": "unavailable", "database": "down"}
    assert "ConnectionError" in logs.getvalue()
    assert "admin" not in logs.getvalue()


async def test_request_id_is_created_or_kept_if_safe(client: httpx.AsyncClient) -> None:
    created = await client.get("/healthz")
    assert len(created.headers["x-request-id"]) == 36
    kept = await client.get("/healthz", headers={"x-request-id": "abc-123"})
    assert kept.headers["x-request-id"] == "abc-123"
    replaced = await client.get("/healthz", headers={"x-request-id": "bad id {}"})
    assert replaced.headers["x-request-id"] != "bad id {}"


@pytest.mark.parametrize("path", ["/api/nothing", "/mcp", "/nothing"])
@pytest.mark.parametrize("method", ["GET", "POST"])
async def test_unknown_routes_return_json(
    client: httpx.AsyncClient, method: str, path: str
) -> None:
    response = await client.request(method, path)
    assert response.status_code == 404
    assert response.json()["code"] == "NOT_FOUND"
    assert response.json()["request_id"] == response.headers["x-request-id"]


class Item(BaseModel):
    quantity: int


@pytest.mark.parametrize("body", ['{"broken"', '{"quantity": "s3cret"}', "[]"])
async def test_bad_input_returns_400_without_echoing_it(body: str) -> None:
    app = FastAPI()
    source = build()
    app.exception_handlers.update(source.exception_handlers)
    app.user_middleware.extend(source.user_middleware)

    @app.post("/items")
    async def create(item: Item) -> Item:
        return item

    async with client_for(app) as client:
        response = await client.post(
            "/items", content=body, headers={"content-type": "application/json"}
        )
    assert response.status_code == 400
    assert response.json()["code"] == "BAD_REQUEST"
    assert "s3cret" not in response.text


async def test_unexpected_errors_are_generic(logs: io.StringIO) -> None:
    app = FastAPI()
    app.user_middleware.extend(build().user_middleware)

    @app.get("/boom")
    async def boom() -> None:
        raise RuntimeError("select * from users")

    async with client_for(app) as client:
        response = await client.get("/boom")
    assert response.status_code == 500
    assert response.json()["code"] == "INTERNAL_ERROR"
    assert response.json()["request_id"] == response.headers["x-request-id"]
    assert "users" not in response.text
    assert "RuntimeError" in logs.getvalue()


async def test_logs_leave_out_headers_and_query_strings(
    client: httpx.AsyncClient, logs: io.StringIO
) -> None:
    await client.get(
        "/api/nothing?token=query-s3cret",
        headers={"authorization": "Bearer header-s3cret", "cookie": "session=cookie-s3cret"},
    )
    assert "/api/nothing" in logs.getvalue()
    assert "s3cret" not in logs.getvalue()


async def test_the_web_app_does_not_answer_for_the_api(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("<h1>Genie</h1>")
    async with client_for(build(web_dir=tmp_path)) as client:
        assert "Genie" in (await client.get("/")).text
        assert "Genie" in (await client.get("/profile")).text
        assert (await client.get("/missing.js")).status_code == 404
        api = await client.get("/api/nothing")
    assert api.status_code == 404
    assert api.json()["code"] == "NOT_FOUND"
