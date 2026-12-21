"""Alembic entry point. twiggy.db.migrate always supplies the connection."""

from alembic import context

from twiggy.db.models import Base

context.configure(
    connection=context.config.attributes["connection"],
    target_metadata=Base.metadata,
    compare_server_default=True,
)
with context.begin_transaction():
    context.run_migrations()
