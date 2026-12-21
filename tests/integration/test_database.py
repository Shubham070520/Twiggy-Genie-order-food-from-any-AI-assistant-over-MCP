import pytest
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
