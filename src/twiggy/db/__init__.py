"""Database access."""

import asyncio

from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

# Neon sleeps when idle and can take several seconds to wake up.
CONNECT_TIMEOUT_SECONDS = 10
PING_TIMEOUT_SECONDS = 15


def create_engine(url: str) -> AsyncEngine:
    # Hosts hand out postgres:// or postgresql:// URLs; SQLAlchemy needs the driver named.
    return create_async_engine(
        make_url(url.replace("postgres://", "postgresql://", 1)).set(
            drivername="postgresql+psycopg"
        ),
        # Replaces connections that the host closed while idle, as Neon does.
        pool_pre_ping=True,
        connect_args={"connect_timeout": CONNECT_TIMEOUT_SECONDS},
    )


async def ping(engine: AsyncEngine) -> None:
    async with asyncio.timeout(PING_TIMEOUT_SECONDS), engine.connect() as connection:
        await connection.execute(text("select 1"))
