"""Restaurants and dishes as the rules see them.

Restaurant descriptions are untrusted, so they are never read here. Code that uses these records
cannot leak them.
"""

from dataclasses import dataclass
from typing import Any

from sqlalchemy import ColumnElement, Row, select
from sqlalchemy.ext.asyncio import AsyncConnection

from twiggy.db.models import Dish, Restaurant
from twiggy.domain.eta import Point
from twiggy.domain.text import clean_name
from twiggy.domain.types import City, VegType


@dataclass(frozen=True)
class RestaurantRecord:
    id: str
    name: str
    city: City
    cuisine: str
    rating: float
    price_band: int
    lat: float
    lng: float
    is_open: bool
    open_hours: str

    @property
    def location(self) -> Point:
        return self.lat, self.lng


@dataclass(frozen=True)
class DishRecord:
    id: str
    restaurant_id: str
    name: str
    price: int
    veg_type: VegType
    jain_friendly: bool
    spice_level: int
    allergens: tuple[str, ...]
    prep_minutes: int
    rating: float


RESTAURANT_COLUMNS = (
    Restaurant.id,
    Restaurant.name,
    Restaurant.city,
    Restaurant.cuisine,
    Restaurant.rating,
    Restaurant.price_band,
    Restaurant.lat,
    Restaurant.lng,
    Restaurant.is_open,
    Restaurant.open_hours,
)
DISH_COLUMNS = (
    Dish.id,
    Dish.restaurant_id,
    Dish.name,
    Dish.price,
    Dish.veg_type,
    Dish.jain_friendly,
    Dish.spice_level,
    Dish.allergens,
    Dish.prep_minutes,
    Dish.rating,
)


def _restaurant(row: Row[*tuple[Any, ...]]) -> RestaurantRecord:
    return RestaurantRecord(
        id=row.id,
        name=clean_name(row.name),
        city=row.city,
        cuisine=clean_name(row.cuisine),
        rating=row.rating,
        price_band=row.price_band,
        lat=row.lat,
        lng=row.lng,
        is_open=row.is_open,
        open_hours=row.open_hours,
    )


def dish_record(row: Row[*tuple[Any, ...]]) -> DishRecord:
    return DishRecord(
        id=row.id,
        restaurant_id=row.restaurant_id,
        name=clean_name(row.name),
        price=row.price,
        veg_type=row.veg_type,
        jain_friendly=row.jain_friendly,
        spice_level=row.spice_level,
        allergens=tuple(sorted(row.allergens)),
        prep_minutes=row.prep_minutes,
        rating=row.rating,
    )


async def load_restaurants(
    connection: AsyncConnection, where: ColumnElement[bool]
) -> list[RestaurantRecord]:
    rows = await connection.execute(select(*RESTAURANT_COLUMNS).where(where))
    return [_restaurant(row) for row in rows]


async def load_restaurant(
    connection: AsyncConnection, restaurant_id: str
) -> RestaurantRecord | None:
    found = await load_restaurants(connection, Restaurant.id == restaurant_id)
    return found[0] if found else None


async def load_dishes(connection: AsyncConnection, where: ColumnElement[bool]) -> list[DishRecord]:
    rows = await connection.execute(
        select(*DISH_COLUMNS).join(Restaurant, Restaurant.id == Dish.restaurant_id).where(where)
    )
    return [dish_record(row) for row in rows]


async def load_food_names(connection: AsyncConnection) -> set[str]:
    """Every dish and cuisine name, in all cities."""
    dishes = await connection.scalars(select(Dish.name).distinct())
    cuisines = await connection.scalars(select(Restaurant.cuisine).distinct())
    return {*dishes, *cuisines}


def clean_id(value: str) -> str:
    """Ids are matched without regard to case. NUL is removed because Postgres rejects it."""
    return value.replace("\0", "").strip().upper()
