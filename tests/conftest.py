import asyncio
import os
import sys
from collections.abc import Callable, Iterator
from uuid import uuid4

import pytest
from sqlalchemy import Connection, make_url, text

from twiggy import db
from twiggy.db import migrate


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


@pytest.fixture(scope="session")
def fresh_database_url(database_url: str) -> Iterator[str]:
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


@pytest.fixture
def connection(fresh_database_url: str) -> Iterator[Connection]:
    """Everything a test does here is undone when it ends."""
    engine = db.create_script_engine(fresh_database_url)
    with engine.connect() as connection:
        transaction = connection.begin()
        yield connection
        transaction.rollback()
    engine.dispose()
