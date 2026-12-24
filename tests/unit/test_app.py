import io
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI, HTTPException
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


@pytest.mark.parametrize("path", ["/api/nothing", "/mcp/nothing", "/nothing"])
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


async def test_alive_does_not_need_the_database() -> None:
    async with client_for(build(database_down)) as client:
        response = await client.get("/livez")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.fixture
async def site(tmp_path: Path) -> AsyncIterator[httpx.AsyncClient]:
    """The app as deployed, with a built web app and a database that is down."""
    (tmp_path / "index.html").write_text("<h1>Genie</h1>")
    async with client_for(build(database_down, web_dir=tmp_path)) as client:
        yield client


async def test_head_reports_health_too(site: httpx.AsyncClient) -> None:
    assert (await site.head("/healthz")).status_code == 503
    assert (await site.head("/livez")).status_code == 200


@pytest.mark.parametrize("path", ["/", "/profile", "/apiary"])
async def test_the_web_app_handles_its_own_pages(site: httpx.AsyncClient, path: str) -> None:
    response = await site.get(path)
    assert response.status_code == 200
    assert "Genie" in response.text


@pytest.mark.parametrize("method", ["GET", "HEAD", "POST", "DELETE"])
@pytest.mark.parametrize(
    "path",
    [
        "/api",
        "/api/",
        "/api/nothing",
        "/mcp/",
        "/mcp/nothing",
        "//api/nothing",
        # MCP clients look here for a sign-in service when their token is refused.
        "/.well-known/oauth-protected-resource",
        "/.well-known/oauth-protected-resource/mcp",
        "/.well-known/oauth-authorization-server",
    ],
)
async def test_the_web_app_does_not_answer_for_the_api(
    site: httpx.AsyncClient, method: str, path: str
) -> None:
    response = await site.request(method, f"http://test{path}")
    assert response.status_code == 404
    assert response.headers["content-type"] == "application/json"


@pytest.mark.parametrize("method", ["GET", "POST", "DELETE"])
async def test_mcp_is_answered_by_the_mcp_endpoint(site: httpx.AsyncClient, method: str) -> None:
    response = await site.request(method, "http://test/mcp")
    assert response.status_code == 401
    assert response.json()["code"] == "UNAUTHENTICATED"


async def test_a_client_with_a_refused_token_is_told_what_to_do(site: httpx.AsyncClient) -> None:
    response = await site.post("/register", json={"client_name": "any MCP client"})
    assert response.status_code == 403
    assert "Create a new one on the Connect page" in response.json()["message"]


async def test_missing_files_are_not_found(site: httpx.AsyncClient) -> None:
    assert (await site.get("/missing.js")).status_code == 404


@pytest.mark.parametrize(
    ("status", "code"),
    [
        (401, "UNAUTHENTICATED"),
        (405, "METHOD_NOT_ALLOWED"),
        (418, "BAD_REQUEST"),
        (500, "INTERNAL_ERROR"),
        (503, "UNAVAILABLE"),
    ],
)
async def test_error_codes_match_the_status(status: int, code: str) -> None:
    app = build()

    @app.get("/fails")
    async def fails() -> None:
        raise HTTPException(status, "details")

    async with client_for(app) as client:
        response = await client.get("/fails")
    assert response.status_code == status
    assert response.json()["code"] == code


@pytest.mark.parametrize("path", ["/", "/livez", "/api/nothing"])
async def test_every_response_refuses_framing_and_sniffing(
    site: httpx.AsyncClient, path: str
) -> None:
    headers = (await site.get(path)).headers
    assert headers["x-frame-options"] == "DENY"
    assert headers["content-security-policy"] == "frame-ancestors 'none'"
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["referrer-policy"] == "same-origin"
