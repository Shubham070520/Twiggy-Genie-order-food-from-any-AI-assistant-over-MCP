"""Builds the web application."""

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager, suppress
from pathlib import Path

import structlog
from fastapi import FastAPI, HTTPException, Response
from starlette.routing import Route

from twiggy import db, simulator
from twiggy.agent.connect import in_process
from twiggy.agent.model import ChatModel, GroqModel
from twiggy.agent.runtime import Genie
from twiggy.api import accounts, chat, events, groups, shopping
from twiggy.api.errors import add_error_handlers
from twiggy.api.limits import BodySizeLimit, Limits, RateLimiter
from twiggy.api.middleware import RequestContextMiddleware
from twiggy.api.schemas import Alive, Health
from twiggy.api.web import WebApp
from twiggy.config import Settings, load_settings
from twiggy.domain.shop import Shop
from twiggy.logs import configure_logging
from twiggy.mcp.http import MCPEndpoint

log = structlog.get_logger()
WEB_DIR = Path("web/dist")
HOW_TO_RECONNECT = (
    "Your Twiggy token is missing, expired or replaced. Create a new one on the Connect page of "
    "the web app and put it in your client's settings."
)


def create_app(
    settings: Settings,
    check_database: Callable[[], Awaitable[None]] | None = None,
    web_dir: Path = WEB_DIR,
    limits: Limits | None = None,
    chat_model: ChatModel | None = None,
) -> FastAPI:
    engine = db.create_engine(settings.database_url.get_secret_value())
    shop = Shop(
        engine,
        speed_kmph=settings.speed_kmph,
        high_value_threshold=settings.high_value_threshold,
        confirmation_ttl_seconds=settings.confirmation_ttl_seconds,
        sim_speed=settings.sim_speed,
    )
    check = check_database or (lambda: db.ping(engine))
    limits = limits or Limits()
    limiter = RateLimiter()
    mcp = MCPEndpoint(shop, limiter, limits)
    if chat_model is None and settings.chat_enabled:
        chat_model = GroqModel(settings.groq_api_key.get_secret_value(), settings.llm_model.strip())
    genie: Genie | None = None

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        if genie is None:
            log.warning("GROQ_API_KEY or LLM_MODEL is not set; chat is unavailable")
        simulation = asyncio.create_task(simulator.run(shop))
        async with mcp.running():
            yield
            if genie is not None:
                await genie.wait_for_turns()  # Replies in progress still need /mcp.
        simulation.cancel()
        with suppress(asyncio.CancelledError):
            await simulation
        await engine.dispose()

    app = FastAPI(title="Twiggy", lifespan=lifespan)
    app.state.shop = shop
    app.state.settings = settings
    app.state.limits = limits
    app.state.limiter = limiter
    if chat_model is not None:
        # Genie calls this app's own /mcp, so it is built once the app exists.
        genie = Genie(shop, chat_model, in_process(app, settings.public_url))
    app.state.genie = genie
    app.add_middleware(BodySizeLimit)
    app.add_middleware(RequestContextMiddleware)
    add_error_handlers(app)

    # HEAD is listed because Starlette would otherwise pass it on to the web app.
    @app.get("/livez")
    @app.head("/livez", include_in_schema=False)
    async def livez() -> Alive:
        """Says the process is running. Hosts can call it often without waking the database."""
        return Alive()

    @app.head("/healthz", include_in_schema=False)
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

    # Twiggy has no sign-in service. An MCP client whose token is refused still tries to register
    # with one here and shows its user the reply, so the reply says what to do.
    @app.post("/register", include_in_schema=False)
    async def register_client() -> None:
        raise HTTPException(403, HOW_TO_RECONNECT)

    app.include_router(accounts.router)
    app.include_router(shopping.router)
    app.include_router(chat.router)
    app.include_router(events.router)
    app.include_router(groups.router)
    app.include_router(groups.guests)
    # The endpoint checks its own bearer token, so it works for any MCP client.
    app.router.routes.append(Route("/mcp", mcp, include_in_schema=False))

    # Register routes above this line, because the web app takes every other address.
    if (web_dir / "index.html").exists():
        app.mount("/", WebApp(directory=web_dir, html=True))
    return app


def app_from_env() -> FastAPI:
    settings = load_settings()
    configure_logging(settings.log_level)
    return create_app(settings)
