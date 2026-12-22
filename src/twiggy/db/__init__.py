"""Database access."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import sqlalchemy
from sqlalchemy import URL, Engine, make_url, text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, create_async_engine

# Neon sleeps when idle and can take several seconds to wake up.
CONNECT_TIMEOUT_SECONDS = 10
PING_TIMEOUT_SECONDS = 15
# Neon suspends after 5 idle minutes, closing its connections. Any connection idle that long is
# older than this, so it is replaced before use. This takes the place of a ping before every
# use, which costs a round trip each time: far from the database, that is a quarter of a second.
RECYCLE_SECONDS = 240


def _driver_url(url: str) -> URL:
    # Hosts hand out postgres:// or postgresql:// URLs; SQLAlchemy needs the driver named.
    return make_url(url.replace("postgres://", "postgresql://", 1)).set(
        drivername="postgresql+psycopg"
    )


def create_engine(url: str) -> AsyncEngine:
    return create_async_engine(
        _driver_url(url),
        pool_recycle=RECYCLE_SECONDS,
        connect_args={"connect_timeout": CONNECT_TIMEOUT_SECONDS},
    )


def create_script_engine(url: str) -> Engine:
    """For migrations and seeding, which run as plain scripts."""
    return sqlalchemy.create_engine(
        _driver_url(url), connect_args={"connect_timeout": CONNECT_TIMEOUT_SECONDS}
    )


@asynccontextmanager
async def reading(engine: AsyncEngine) -> AsyncIterator[AsyncConnection]:
    """A connection for reads only, without BEGIN and ROLLBACK.

    Postgres's default isolation, read committed, gives each statement its own snapshot even
    inside a transaction, so reads see the same data either way; this saves two round trips.
    Writes, and reads that lock rows, still use engine.begin().
    """
    async with engine.connect() as connection:
        await connection.execution_options(isolation_level="AUTOCOMMIT")
        yield connection


async def ping(engine: AsyncEngine) -> None:
    async with asyncio.timeout(PING_TIMEOUT_SECONDS), engine.connect() as connection:
        await connection.execute(text("select 1"))
