"""Test users, sample dishes and small helpers shared by the integration tests."""

from collections.abc import Callable, Iterable
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncEngine

from twiggy.db.dataset import DishRow, load_catalogue
from twiggy.db.models import CityRow, Profile, User
from twiggy.domain.errors import DomainError, ErrorCode
from twiggy.domain.guardrails import StatedConstraints
from twiggy.domain.types import City, Diet

SPEED = 20.0


async def new_shopper(
    engine: AsyncEngine,
    diet: Diet = Diet.NONVEG,
    allergens: Iterable[str] = (),
    city: City = City.BENGALURU,
    budget: int | None = None,
) -> UUID:
    """A user at the centre of their city, as the eval token endpoint will create."""
    async with engine.begin() as connection:
        user_id = (
            await connection.execute(insert(User).values(is_eval=True).returning(User.id))
        ).scalar_one()
        centre = (
            await connection.execute(select(CityRow.lat, CityRow.lng).where(CityRow.name == city))
        ).one()
        await connection.execute(
            insert(Profile).values(
                user_id=user_id,
                city=city,
                lat=centre.lat,
                lng=centre.lng,
                diet=diet,
                allergens=list(allergens),
                default_budget=budget,
            )
        )
    return user_id


DATA = load_catalogue()
PLACES = {r.id: r for r in DATA.restaurants}


def dish(wanted: Callable[[DishRow], bool], city: City = City.BENGALURU) -> DishRow:
    """The first dish that fits, at an open restaurant in the city."""
    return next(
        d
        for d in DATA.dishes
        if wanted(d) and PLACES[d.restaurant_id].is_open and PLACES[d.restaurant_id].city == city
    )


FIRST = dish(lambda d: True)
SECOND = dish(lambda d: d.restaurant_id == FIRST.restaurant_id and d.id != FIRST.id)
ELSEWHERE = dish(lambda d: d.restaurant_id != FIRST.restaurant_id)
PEANUT = dish(lambda d: "peanut" in d.allergens)
BESIDE_PEANUT = dish(
    lambda d: d.restaurant_id == PEANUT.restaurant_id and "peanut" not in d.allergens
)


async def run(engine: AsyncEngine, statement: Any) -> None:
    async with engine.begin() as connection:
        await connection.execute(statement)


def stated(**values: Any) -> StatedConstraints:
    return StatedConstraints.model_validate(values)


async def refused(call: Any) -> ErrorCode:
    with pytest.raises(DomainError) as caught:
        await call
    assert caught.value.problem.next_step
    return caught.value.problem.code
