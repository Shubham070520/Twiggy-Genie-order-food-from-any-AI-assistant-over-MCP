"""Loads the catalogue. Safe to repeat: it never touches users, carts or orders."""

from collections.abc import Sequence
from typing import Any

from sqlalchemy import Connection
from sqlalchemy.dialects.postgresql import insert

from twiggy.db.dataset import Catalogue
from twiggy.db.models import Base, CityRow, Dish, Restaurant


def _upsert(connection: Connection, model: type[Base], rows: Sequence[dict[str, Any]]) -> None:
    table = model.__table__
    key = [column.name for column in table.primary_key]
    statement = insert(model)
    statement = statement.on_conflict_do_update(
        index_elements=key,
        set_={name: statement.excluded[name] for name in rows[0] if name not in key},
    )
    connection.execute(statement, rows)


def seed(connection: Connection, catalogue: Catalogue) -> None:
    """The caller owns the transaction, so a failure leaves nothing half loaded."""
    _upsert(
        connection,
        CityRow,
        [
            {"name": city, "lat": lat, "lng": lng}
            for city, (lat, lng) in catalogue.city_centres().items()
        ],
    )
    _upsert(connection, Restaurant, [row.model_dump() for row in catalogue.restaurants])
    _upsert(connection, Dish, [row.model_dump() for row in catalogue.dishes])
