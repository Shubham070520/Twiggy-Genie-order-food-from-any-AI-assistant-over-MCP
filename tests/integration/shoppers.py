"""Test users, and the settings every catalogue and cart test shares."""

from collections.abc import Iterable
from uuid import UUID

from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncEngine

from twiggy.db.models import CityRow, Profile, User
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
