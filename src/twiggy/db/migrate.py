"""Runs and creates migrations."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, text

_LOCK_ID = 7_160_001  # Any fixed number, used only for migrations.


def _config(connection: Connection) -> Config:
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).parent / "migrations"))
    config.attributes["connection"] = connection
    return config


def upgrade(connection: Connection) -> None:
    # Two servers starting together must not run the same migration.
    connection.execute(text("select pg_advisory_xact_lock(:id)"), {"id": _LOCK_ID})
    command.upgrade(_config(connection), "head")


def downgrade(connection: Connection) -> None:
    command.downgrade(_config(connection), "base")


def check(connection: Connection) -> None:
    """Fails if the tables in models.py differ from the migrations."""
    command.check(_config(connection))


def create_revision(connection: Connection, message: str) -> None:
    command.revision(_config(connection), message, autogenerate=True)
