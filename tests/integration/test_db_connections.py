"""Reads skip BEGIN and ROLLBACK; writes keep their transactions."""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from twiggy import db

# now() is fixed when a transaction begins; statement_timestamp() is when this statement began.
# After a short sleep they differ only inside a transaction.
IN_TRANSACTION = "select now() <> statement_timestamp()"


async def _in_transaction(connection: AsyncConnection) -> bool:
    await connection.execute(text("select pg_sleep(0.01)"))
    result: bool = (await connection.execute(text(IN_TRANSACTION))).scalar_one()
    return result


async def test_reads_run_without_a_transaction(engine: AsyncEngine) -> None:
    async with db.reading(engine) as connection:
        assert not await _in_transaction(connection)


async def test_a_read_does_not_leave_autocommit_on_for_the_next_write(engine: AsyncEngine) -> None:
    async with db.reading(engine) as connection:
        await connection.execute(text("select 1"))
    # The pool holds one connection, so the write gets the same one back. Checkout's row locks
    # depend on it being transactional again.
    async with engine.begin() as connection:
        assert await _in_transaction(connection)


def test_connections_are_recycled_instead_of_pinged() -> None:
    engine = db.create_engine("postgresql://u:p@localhost/x")
    assert engine.pool._recycle == db.RECYCLE_SECONDS
    assert not engine.pool._pre_ping
    assert db.RECYCLE_SECONDS < 300  # Neon closes connections after 5 idle minutes.
