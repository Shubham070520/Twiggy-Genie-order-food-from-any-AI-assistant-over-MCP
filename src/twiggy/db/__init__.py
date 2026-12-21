"""Database access."""

import asyncio

from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine


def create_engine(url: str) -> AsyncEngine:
    # Hosts hand out postgres:// or postgresql:// URLs; SQLAlchemy needs the driver named.
    return create_async_engine(
        make_url(url.replace("postgres://", "postgresql://", 1)).set(
            drivername="postgresql+psycopg"
        ),
        # Replaces connections that the host closed while idle, as Neon does.
        pool_pre_ping=True,
        connect_args={"connect_timeout": 3},
    )


async def ping(engine: AsyncEngine) -> None:
    async with asyncio.timeout(5), engine.connect() as connection:
        await connection.execute(text("select 1"))
