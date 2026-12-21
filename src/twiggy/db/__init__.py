"""Database access."""

import asyncio

import sqlalchemy
from sqlalchemy import URL, Engine, make_url, text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

# Neon sleeps when idle and can take several seconds to wake up.
CONNECT_TIMEOUT_SECONDS = 10
PING_TIMEOUT_SECONDS = 15


def _driver_url(url: str) -> URL:
    # Hosts hand out postgres:// or postgresql:// URLs; SQLAlchemy needs the driver named.
    return make_url(url.replace("postgres://", "postgresql://", 1)).set(
        drivername="postgresql+psycopg"
    )


def create_engine(url: str) -> AsyncEngine:
    return create_async_engine(
        _driver_url(url),
        # Replaces connections that the host closed while idle, as Neon does.
        pool_pre_ping=True,
        connect_args={"connect_timeout": CONNECT_TIMEOUT_SECONDS},
    )


def create_script_engine(url: str) -> Engine:
    """For migrations and seeding, which run as plain scripts."""
    return sqlalchemy.create_engine(
        _driver_url(url), connect_args={"connect_timeout": CONNECT_TIMEOUT_SECONDS}
    )


async def ping(engine: AsyncEngine) -> None:
    async with asyncio.timeout(PING_TIMEOUT_SECONDS), engine.connect() as connection:
        await connection.execute(text("select 1"))
