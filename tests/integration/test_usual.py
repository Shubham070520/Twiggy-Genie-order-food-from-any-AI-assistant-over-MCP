"""The dishes a user orders most (G2), against real past orders."""

from uuid import UUID

import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncEngine

from tests.integration.shoppers import (
    ELSEWHERE,
    FIRST,
    PEANUT,
    PLACES,
    SPEED,
    new_shopper,
    run,
)
from twiggy.db.models import Profile, Restaurant
from twiggy.domain import cart
from twiggy.domain.checkout import place_order, preview_order
from twiggy.domain.errors import ErrorCode
from twiggy.domain.orders import cancel_order
from twiggy.domain.shop import Shop
from twiggy.domain.types import City
from twiggy.domain.usual import UsualDish, usual_dishes


@pytest.fixture
def shop(engine: AsyncEngine) -> Shop:
    return Shop(engine, speed_kmph=SPEED)


@pytest.fixture
async def user(engine: AsyncEngine) -> UUID:
    return await new_shopper(engine)


async def order(shop: Shop, user: UUID, dish_id: str) -> str:
    await cart.add_to_cart(shop.engine, user, dish_id, speed_kmph=SPEED)
    preview = await preview_order(shop, user)
    placed = await place_order(shop, user, preview.confirmation_id)
    assert placed.order
    return placed.order.id


async def usual(shop: Shop, user: UUID) -> list[UsualDish]:
    return (await usual_dishes(shop.engine, user, speed_kmph=SPEED)).dishes


async def test_ext_01_no_past_orders_gives_an_empty_list(shop: Shop, user: UUID) -> None:
    assert await usual(shop, user) == []


async def test_the_most_ordered_dish_comes_first(shop: Shop, user: UUID) -> None:
    await order(shop, user, FIRST.id)
    await order(shop, user, FIRST.id)
    await order(shop, user, ELSEWHERE.id)
    dishes = await usual(shop, user)
    assert [(d.dish_id, d.times_ordered) for d in dishes] == [(FIRST.id, 2), (ELSEWHERE.id, 1)]
    assert all(d.problem is None and d.eta_minutes for d in dishes)
    assert dishes[0].restaurant_name == PLACES[FIRST.restaurant_id].name


async def test_cancelled_and_other_peoples_orders_do_not_count(shop: Shop, user: UUID) -> None:
    await cancel_order(shop, user, await order(shop, user, FIRST.id))
    await order(shop, await new_shopper(shop.engine), ELSEWHERE.id)
    assert await usual(shop, user) == []


async def test_ext_02_a_new_allergy_flags_the_usual_dish(shop: Shop, user: UUID) -> None:
    await order(shop, user, PEANUT.id)
    await run(
        shop.engine,
        update(Profile).where(Profile.user_id == user).values(allergens=["peanut"]),
    )
    (found,) = await usual(shop, user)
    assert found.problem
    assert found.problem.code == ErrorCode.ALLERGEN_CONFLICT


async def test_ext_02_a_closed_restaurant_or_new_city_is_flagged(shop: Shop, user: UUID) -> None:
    await order(shop, user, FIRST.id)
    here = Restaurant.id == FIRST.restaurant_id
    await run(shop.engine, update(Restaurant).where(here).values(is_open=False))
    try:
        (closed,) = await usual(shop, user)
    finally:
        await run(shop.engine, update(Restaurant).where(here).values(is_open=True))
    assert closed.problem
    assert closed.problem.code == ErrorCode.RESTAURANT_CLOSED

    await run(shop.engine, update(Profile).where(Profile.user_id == user).values(city=City.MUMBAI))
    (moved,) = await usual(shop, user)
    assert moved.problem
    assert moved.problem.code == ErrorCode.OUT_OF_AREA
    assert moved.eta_minutes is None
