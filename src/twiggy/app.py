"""Builds the web application."""

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

import structlog
from fastapi import FastAPI, Response
from starlette.exceptions import HTTPException

from twiggy import db
from twiggy.api.errors import add_error_handlers
from twiggy.api.middleware import RequestContextMiddleware
from twiggy.api.schemas import Health
from twiggy.api.web import WebApp
from twiggy.config import Settings, load_settings
from twiggy.logs import configure_logging

log = structlog.get_logger()
WEB_DIR = Path("web/dist")


def create_app(
    settings: Settings,
    check_database: Callable[[], Awaitable[None]] | None = None,
    web_dir: Path = WEB_DIR,
) -> FastAPI:
    engine = db.create_engine(settings.database_url.get_secret_value())
    check = check_database or (lambda: db.ping(engine))

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        if not settings.chat_enabled:
            log.warning("OPENROUTER_API_KEY or LLM_MODEL is not set; chat is unavailable")
        yield
        await engine.dispose()

    app = FastAPI(title="Twiggy", lifespan=lifespan)
    app.add_middleware(RequestContextMiddleware)
    add_error_handlers(app)

    @app.get("/healthz", responses={503: {"model": Health}})
    async def healthz(response: Response) -> Health:
        response.headers["cache-control"] = "no-store"
        try:
            await check()
        except Exception as error:
            # The type is enough to act on; driver messages can include connection details.
            log.error("database health check failed", error=type(error).__name__)
            response.status_code = 503
            return Health(status="unavailable", database="down")
        return Health(status="ok", database="up")

    # Register real routes above this line. It stops the web app answering for the API.
    methods = ["GET", "POST", "PUT", "PATCH", "DELETE"]

    @app.api_route("/api/{path:path}", methods=methods, include_in_schema=False)
    @app.api_route("/mcp", methods=methods, include_in_schema=False)
    async def not_found() -> None:
        raise HTTPException(404)

    if (web_dir / "index.html").exists():
        app.mount("/", WebApp(directory=web_dir, html=True))
    return app


def app_from_env() -> FastAPI:
    settings = load_settings()
    configure_logging(settings.log_level)
    return create_app(settings)
