import asyncio

import pytest
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError

from twiggy import db


@pytest.mark.parametrize("scheme", ["postgres", "postgresql"])
async def test_ping_answers(database_url: str, scheme: str) -> None:
    engine = db.create_engine(f"{scheme}://{database_url.split('://', 1)[1]}")
    try:
        await db.ping(engine)
    finally:
        await engine.dispose()


async def test_ping_fails_when_nothing_is_listening() -> None:
    engine = db.create_engine("postgresql://nobody@127.0.0.1:1/none")
    try:
        with pytest.raises(OperationalError):
            await db.ping(engine)
    finally:
        await engine.dispose()


async def test_dep_02_waits_for_a_database_that_is_waking_up(database_url: str) -> None:
    """Neon sleeps when idle, and the first connection can take several seconds."""
    url = make_url(database_url)

    proxy_closed = asyncio.Event()

    async def pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            while data := await reader.read(65536):
                writer.write(data)
                await writer.drain()
        except ConnectionError:
            pass  # One side hung up, which is how a connection normally ends here.
        finally:
            writer.close()

    async def slow_start(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await asyncio.sleep(6)
        db_reader, db_writer = await asyncio.open_connection(url.host, url.port or 5432)
        await asyncio.gather(pipe(reader, db_writer), pipe(db_reader, writer))
        await asyncio.gather(db_writer.wait_closed(), writer.wait_closed(), return_exceptions=True)
        proxy_closed.set()

    server = await asyncio.start_server(slow_start, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    slow_url = url.set(host="127.0.0.1", port=port).render_as_string(hide_password=False)
    engine = db.create_engine(slow_url)
    try:
        await db.ping(engine)
    finally:
        await engine.dispose()
        server.close()
    async with asyncio.timeout(5):
        await proxy_closed.wait()
