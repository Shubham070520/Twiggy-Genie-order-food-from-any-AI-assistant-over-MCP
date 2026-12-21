import asyncio
from collections.abc import AsyncIterator, Callable
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncEngine

from tests.integration.shoppers import SPEED, new_shopper
from twiggy.db.dataset import DishRow, load_catalogue
from twiggy.db.models import Cart, Dish, Profile, Restaurant
from twiggy.domain import cart
from twiggy.domain.cart import CartView
from twiggy.domain.errors import DomainError, ErrorCode
from twiggy.domain.guardrails import StatedConstraints
from twiggy.domain.types import City, Diet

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


async def add(engine: AsyncEngine, user: UUID, dish_id: str, *args: Any, **kw: Any) -> CartView:
    return await cart.add_to_cart(engine, user, dish_id, *args, speed_kmph=SPEED, **kw)


async def change(engine: AsyncEngine, user: UUID, dish_id: str, quantity: Any) -> CartView:
    return await cart.update_cart_item(engine, user, dish_id, quantity, speed_kmph=SPEED)


async def view(engine: AsyncEngine, user: UUID) -> CartView:
    return await cart.view_cart(engine, user, speed_kmph=SPEED)


async def version(engine: AsyncEngine, user: UUID) -> int:
    async with engine.connect() as connection:
        found = await connection.execute(select(Cart.version).where(Cart.user_id == user))
        return found.scalar_one_or_none() or 0


async def run(engine: AsyncEngine, statement: Any) -> None:
    async with engine.begin() as connection:
        await connection.execute(statement)


def quantities(cart_view: CartView) -> dict[str, int]:
    return {item.dish_id: item.quantity for item in cart_view.items}


def stated(**values: Any) -> StatedConstraints:
    return StatedConstraints.model_validate(values)


@pytest.fixture
async def user(engine: AsyncEngine) -> UUID:
    return await new_shopper(engine)


@pytest.fixture
async def closing(engine: AsyncEngine) -> AsyncIterator[None]:
    """Reopens the restaurant afterwards, because all tests share one catalogue."""
    yield
    await run(
        engine,
        update(Restaurant).where(Restaurant.id == FIRST.restaurant_id).values(is_open=True),
    )


async def refused(call: Any) -> ErrorCode:
    with pytest.raises(DomainError) as caught:
        await call
    assert caught.value.problem.next_step
    return caught.value.problem.code


# --- Quantities


async def test_an_unused_cart_is_empty_and_viewing_saves_nothing(
    engine: AsyncEngine, user: UUID
) -> None:
    empty = await view(engine, user)
    assert (empty.items, empty.total, empty.eta_minutes, empty.restaurant) == ([], 0, None, None)
    async with engine.connect() as connection:
        rows = select(func.count()).select_from(Cart).where(Cart.user_id == user)
        assert (await connection.execute(rows)).scalar_one() == 0


async def test_cart_01_adding_again_increases_the_quantity(engine: AsyncEngine, user: UUID) -> None:
    await add(engine, user, FIRST.id)
    result = await add(engine, user, FIRST.id, 2)
    assert quantities(result) == {FIRST.id: 3}
    assert result.total == FIRST.price * 3
    assert result == await view(engine, user)


@pytest.mark.parametrize("quantity", [0, -1, 1.5, "two", True, 51, 100_000])
async def test_cart_02_03_bad_quantities_change_nothing(
    engine: AsyncEngine, user: UUID, quantity: Any
) -> None:
    await add(engine, user, FIRST.id)
    assert await refused(add(engine, user, FIRST.id, quantity)) == ErrorCode.INVALID_QUANTITY
    if quantity != 0:
        assert await refused(change(engine, user, FIRST.id, quantity)) == ErrorCode.INVALID_QUANTITY
    assert quantities(await view(engine, user)) == {FIRST.id: 1}


async def test_cart_03_the_limit_counts_what_is_already_there(
    engine: AsyncEngine, user: UUID
) -> None:
    await add(engine, user, FIRST.id, 50)
    assert await refused(add(engine, user, FIRST.id)) == ErrorCode.INVALID_QUANTITY


async def test_cart_04_09_removing_the_last_item_frees_the_cart(
    engine: AsyncEngine, user: UUID
) -> None:
    await add(engine, user, FIRST.id)
    await add(engine, user, SECOND.id)
    left = await change(engine, user, FIRST.id, 0)
    assert quantities(left) == {SECOND.id: 1}
    assert left.restaurant is not None
    empty = await change(engine, user, SECOND.id, 0)
    assert (empty.items, empty.restaurant) == ([], None)
    assert quantities(await add(engine, user, ELSEWHERE.id)) == {ELSEWHERE.id: 1}


async def test_cart_05_updates_need_the_dish_in_the_cart(engine: AsyncEngine, user: UUID) -> None:
    assert await refused(change(engine, user, FIRST.id, 2)) == ErrorCode.NOT_FOUND
    assert (await view(engine, user)).items == []


async def test_the_last_item_changed_comes_last(engine: AsyncEngine, user: UUID) -> None:
    await add(engine, user, FIRST.id)
    await add(engine, user, SECOND.id)
    assert (await view(engine, user)).items[-1].dish_id == SECOND.id
    assert (await change(engine, user, FIRST.id, 2)).items[-1].dish_id == FIRST.id


async def test_cart_15_ids_ignore_case_and_unknown_ids_are_refused(
    engine: AsyncEngine, user: UUID
) -> None:
    assert quantities(await add(engine, user, FIRST.id.lower())) == {FIRST.id: 1}
    assert await refused(add(engine, user, "D9999")) == ErrorCode.NOT_FOUND


async def test_the_version_rises_only_on_changes(engine: AsyncEngine, user: UUID) -> None:
    await add(engine, user, FIRST.id)
    assert await version(engine, user) == 1
    await change(engine, user, FIRST.id, 1)
    await view(engine, user)
    await refused(add(engine, user, "D9999"))
    assert await version(engine, user) == 1
    await change(engine, user, FIRST.id, 0)
    await add(engine, user, FIRST.id)
    assert await version(engine, user) == 3


# --- Restaurants


async def test_cart_06_one_restaurant_per_cart(engine: AsyncEngine, user: UUID) -> None:
    await add(engine, user, FIRST.id)
    with pytest.raises(DomainError, match=PLACES[FIRST.restaurant_id].name) as caught:
        await add(engine, user, ELSEWHERE.id)
    assert caught.value.problem.code == ErrorCode.CART_RESTAURANT_MISMATCH
    assert quantities(await view(engine, user)) == {FIRST.id: 1}


async def test_cart_07_a_failed_replacement_keeps_the_old_cart(engine: AsyncEngine) -> None:
    closed = next(d for d in DATA.dishes if not PLACES[d.restaurant_id].is_open)
    city = PLACES[closed.restaurant_id].city
    user = await new_shopper(engine, city=city, allergens=["peanut"])
    old = dish(lambda d: "peanut" not in d.allergens, city)
    unsafe = dish(lambda d: "peanut" in d.allergens and d.restaurant_id != old.restaurant_id, city)
    await add(engine, user, old.id)
    for bad, code in [
        (closed.id, ErrorCode.RESTAURANT_CLOSED),
        (unsafe.id, ErrorCode.ALLERGEN_CONFLICT),
        ("D9999", ErrorCode.NOT_FOUND),
    ]:
        assert await refused(add(engine, user, bad, replace_cart=True)) == code
    assert quantities(await view(engine, user)) == {old.id: 1}


async def test_cart_08_replacing_keeps_allergies_but_not_the_price_limit(
    engine: AsyncEngine, user: UUID
) -> None:
    new = dish(lambda d: d.restaurant_id != FIRST.restaurant_id and "egg" not in d.allergens)
    await add(engine, user, FIRST.id, constraints=stated(allergens=["egg"], max_total=100))
    result = await add(engine, user, new.id, replace_cart=True)
    assert quantities(result) == {new.id: 1}
    assert result.constraints.allergens == ["egg"]
    assert result.constraints.max_total is None


async def test_replace_cart_keeps_dishes_from_the_same_restaurant(
    engine: AsyncEngine, user: UUID
) -> None:
    await add(engine, user, FIRST.id)
    result = await add(engine, user, SECOND.id, replace_cart=True)
    assert quantities(result) == {FIRST.id: 1, SECOND.id: 1}


async def test_other_cities_do_not_deliver(engine: AsyncEngine) -> None:
    user = await new_shopper(engine, city=City.PUNE)
    assert await refused(add(engine, user, FIRST.id)) == ErrorCode.OUT_OF_AREA


@pytest.mark.usefixtures("closing")
async def test_cart_13_a_restaurant_that_closes_blocks_the_order(
    engine: AsyncEngine, user: UUID
) -> None:
    await add(engine, user, FIRST.id)
    await run(
        engine,
        update(Restaurant).where(Restaurant.id == FIRST.restaurant_id).values(is_open=False),
    )
    shown = await view(engine, user)
    assert quantities(shown) == {FIRST.id: 1}
    assert [p.code for p in shown.problems] == [ErrorCode.RESTAURANT_CLOSED]
    assert await refused(change(engine, user, FIRST.id, 2)) == ErrorCode.RESTAURANT_CLOSED
    assert (await change(engine, user, FIRST.id, 0)).problems == []


async def test_cart_14_moving_city_blocks_the_order(engine: AsyncEngine, user: UUID) -> None:
    await add(engine, user, FIRST.id)
    await run(engine, update(Profile).where(Profile.user_id == user).values(city=City.PUNE))
    shown = await view(engine, user)
    assert [p.code for p in shown.problems] == [ErrorCode.OUT_OF_AREA]
    assert shown.eta_minutes is None
    assert (await cart.clear_cart(engine, user, speed_kmph=SPEED)).items == []


# --- Diet and allergens


async def test_diet_04_the_kathi_roll_contains_egg(engine: AsyncEngine) -> None:
    roll = dish(lambda d: d.name.startswith("Chicken Kathi Roll"))
    user = await new_shopper(engine, allergens=["egg"])
    assert await refused(add(engine, user, roll.id)) == ErrorCode.ALLERGEN_CONFLICT


async def test_diet_13_14_chat_can_tighten_but_not_relax(engine: AsyncEngine) -> None:
    chicken = dish(lambda d: d.veg_type == "nonveg")
    veg_user = await new_shopper(engine, Diet.VEG)
    looser = stated(diet="nonveg")
    assert (
        await refused(add(engine, veg_user, chicken.id, constraints=looser))
        == ErrorCode.DIET_CONFLICT
    )
    user = await new_shopper(engine)
    assert (
        await refused(add(engine, user, chicken.id, constraints=stated(diet="veg")))
        == ErrorCode.DIET_CONFLICT
    )
    async with engine.connect() as connection:
        saved = await connection.execute(select(Profile.diet).where(Profile.user_id == user))
        assert saved.scalar_one() == Diet.NONVEG


async def test_diet_18_an_allergy_is_remembered_even_when_the_dish_is_refused(
    engine: AsyncEngine, user: UUID
) -> None:
    limits = stated(allergens=["peanuts"], max_total=100)
    assert (
        await refused(add(engine, user, PEANUT.id, constraints=limits))
        == ErrorCode.ALLERGEN_CONFLICT
    )
    assert await refused(add(engine, user, PEANUT.id)) == ErrorCode.ALLERGEN_CONFLICT
    shown = await view(engine, user)
    assert shown.items == []
    assert shown.constraints.allergens == ["peanut"]
    assert shown.constraints.max_total is None


async def test_diet_16_a_later_allergy_flags_dishes_already_there(
    engine: AsyncEngine, user: UUID
) -> None:
    await add(engine, user, PEANUT.id)
    result = await add(engine, user, BESIDE_PEANUT.id, constraints=stated(allergens=["groundnut"]))
    flagged = [item.dish_id for item in result.items if item.conflict]
    assert flagged == [PEANUT.id]
    assert [p.code for p in result.problems] == [ErrorCode.ALLERGEN_CONFLICT]
    assert await refused(change(engine, user, PEANUT.id, 2)) == ErrorCode.ALLERGEN_CONFLICT
    assert (await change(engine, user, PEANUT.id, 0)).problems == []


async def test_diet_17_a_new_profile_allergy_applies_at_once(
    engine: AsyncEngine, user: UUID
) -> None:
    await add(engine, user, PEANUT.id)
    await run(
        engine, update(Profile).where(Profile.user_id == user).values(allergens=["Groundnuts"])
    )
    assert [p.code for p in (await view(engine, user)).problems] == [ErrorCode.ALLERGEN_CONFLICT]


# --- Limits


async def test_limits_warn_but_do_not_block(engine: AsyncEngine) -> None:
    user = await new_shopper(engine, budget=FIRST.price)
    within = await add(engine, user, FIRST.id, constraints=stated(max_total=FIRST.price))
    assert within.warnings == []
    over = await change(engine, user, FIRST.id, 2)
    assert over.problems == []
    assert ["limit the user stated" in over.warnings[0], "budget" in over.warnings[1]] == [True] * 2


async def test_srch_17_a_slower_dish_raises_the_eta(engine: AsyncEngine, user: UUID) -> None:
    menu = [d for d in DATA.dishes if d.restaurant_id == FIRST.restaurant_id]
    fast = min(menu, key=lambda d: d.prep_minutes)
    slow = max(menu, key=lambda d: d.prep_minutes)
    first = await add(engine, user, fast.id)
    assert first.eta_minutes is not None
    limit = stated(max_eta_minutes=first.eta_minutes)
    result = await add(engine, user, slow.id, constraints=limit)
    assert result.eta_minutes == first.eta_minutes + slow.prep_minutes - fast.prep_minutes
    assert "longer than" in result.warnings[0]


async def test_dat_07_the_cart_follows_price_changes(engine: AsyncEngine, user: UUID) -> None:
    await add(engine, user, FIRST.id, 2)
    try:
        await run(engine, update(Dish).where(Dish.id == FIRST.id).values(price=999))
        assert (await view(engine, user)).total == 1998
    finally:
        await run(engine, update(Dish).where(Dish.id == FIRST.id).values(price=FIRST.price))


async def test_clearing_keeps_allergies(engine: AsyncEngine, user: UUID) -> None:
    await add(engine, user, BESIDE_PEANUT.id, constraints=stated(allergens=["nuts"], max_total=9))
    empty = await cart.clear_cart(engine, user, speed_kmph=SPEED)
    assert (empty.items, empty.restaurant, empty.constraints.max_total) == ([], None, None)
    assert empty.constraints.allergens == ["peanut", "tree_nut"]


# --- Lapsing


@pytest.mark.parametrize(("hours", "kept"), [(23, True), (25, False)])
async def test_cart_18_stated_constraints_lapse_after_a_day(
    engine: AsyncEngine, hours: int, kept: bool
) -> None:
    user = await new_shopper(engine, allergens=["soy"])
    safe = dish(lambda d: not d.allergens)
    beside = dish(
        lambda d: (
            d.restaurant_id == safe.restaurant_id and d.id != safe.id and "soy" not in d.allergens
        )
    )
    await add(engine, user, safe.id, constraints=stated(allergens=["mustard"], max_total=5000))
    await run(
        engine,
        update(Cart)
        .where(Cart.user_id == user)
        .values(updated_at=func.now() - text(f"interval '{hours} hours'")),
    )
    expected = ["mustard", "soy"] if kept else ["soy"]
    assert (await view(engine, user)).constraints.allergens == expected
    # A change afterwards must not bring lapsed constraints back.
    result = await add(engine, user, beside.id)
    assert result.constraints.allergens == expected
    assert result.constraints.max_total == (5000 if kept else None)


# --- Simultaneous changes


async def test_cart_11_12_simultaneous_adds_all_count(engine: AsyncEngine, user: UUID) -> None:
    await asyncio.gather(*(add(engine, user, d) for d in [FIRST.id, SECOND.id] * 5))
    assert quantities(await view(engine, user)) == {FIRST.id: 5, SECOND.id: 5}
    assert await version(engine, user) == 10


async def test_simultaneous_adds_cannot_mix_restaurants(engine: AsyncEngine, user: UUID) -> None:
    results = await asyncio.gather(
        add(engine, user, FIRST.id), add(engine, user, ELSEWHERE.id), return_exceptions=True
    )
    [error] = [r for r in results if isinstance(r, DomainError)]
    assert error.problem.code == ErrorCode.CART_RESTAURANT_MISMATCH
    assert len((await view(engine, user)).items) == 1


async def test_carts_are_separate(engine: AsyncEngine, user: UUID) -> None:
    await add(engine, user, FIRST.id)
    assert (await view(engine, await new_shopper(engine))).items == []
