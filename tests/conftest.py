import asyncio
import os
import sys
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import contextmanager
from uuid import uuid4

import pytest
from sqlalchemy import Connection, make_url, text
from sqlalchemy.ext.asyncio import AsyncEngine

from twiggy import db
from twiggy.db import migrate
from twiggy.db.dataset import load_catalogue
from twiggy.db.seed import seed


def pytest_asyncio_loop_factories() -> dict[str, Callable[[], asyncio.AbstractEventLoop]]:
    # psycopg cannot use the default Windows event loop.
    return {
        "default": asyncio.SelectorEventLoop if sys.platform == "win32" else asyncio.new_event_loop
    }


@pytest.fixture(scope="session")
def database_url() -> str:
    url = os.environ.get("TEST_DATABASE_URL")
    if url:
        return url
    if os.environ.get("CI"):
        pytest.fail("TEST_DATABASE_URL must be set in CI")
    pytest.skip("TEST_DATABASE_URL is not set")


@contextmanager
def _new_database(database_url: str) -> Iterator[str]:
    """A new, migrated database that is dropped afterwards, so tests never touch existing data."""
    url = make_url(database_url)
    if (url.host or "").endswith(".neon.tech"):
        pytest.fail("Do not run these tests against Neon; use a local database")
    name = f"twiggy_test_{uuid4().hex[:12]}"
    admin = db.create_script_engine(database_url).execution_options(isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f"create database {name}"))
    try:
        fresh = url.set(database=name).render_as_string(hide_password=False)
        engine = db.create_script_engine(fresh)
        with engine.begin() as connection:
            migrate.upgrade(connection)
        engine.dispose()
        yield fresh
    finally:
        with admin.connect() as connection:
            connection.execute(text(f"drop database {name} with (force)"))
        admin.dispose()


@pytest.fixture(scope="session")
def fresh_database_url(database_url: str) -> Iterator[str]:
    with _new_database(database_url) as url:
        yield url


@pytest.fixture(scope="session")
def seeded_database_url(database_url: str) -> Iterator[str]:
    """Holds the whole catalogue. Tests commit here, so each one creates its own users."""
    with _new_database(database_url) as url:
        engine = db.create_script_engine(url)
        with engine.begin() as connection:
            seed(connection, load_catalogue())
        engine.dispose()
        yield url


@pytest.fixture
async def engine(seeded_database_url: str) -> AsyncIterator[AsyncEngine]:
    engine = db.create_engine(seeded_database_url)
    yield engine
    await engine.dispose()


@pytest.fixture
def connection(fresh_database_url: str) -> Iterator[Connection]:
    """Everything a test does here is undone when it ends."""
    engine = db.create_script_engine(fresh_database_url)
    with engine.connect() as connection:
        transaction = connection.begin()
        yield connection
        transaction.rollback()
    engine.dispose()
