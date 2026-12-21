import asyncio
from collections.abc import AsyncIterator
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from tests.integration.shoppers import (
    BESIDE_PEANUT,
    FIRST,
    PEANUT,
    SECOND,
    SPEED,
    new_shopper,
    refused,
    run,
    stated,
)
from twiggy.db.models import Confirmation, Dish, Order, Profile, Restaurant
from twiggy.domain import cart
from twiggy.domain.cart import CartView
from twiggy.domain.checkout import Placement, Preview, place_order, preview_order
from twiggy.domain.errors import DomainError, ErrorCode
from twiggy.domain.shop import Shop
from twiggy.domain.types import City, OrderStatus

HIGH = 10**9  # A threshold no order reaches, for tests that are not about price.


@pytest.fixture
def shop(engine: AsyncEngine) -> Shop:
    return Shop(engine, speed_kmph=SPEED, high_value_threshold=HIGH)


@pytest.fixture
def real_shop(engine: AsyncEngine) -> Shop:
    """With the real ₹2,000 rule."""
    return Shop(engine, speed_kmph=SPEED)


@pytest.fixture
async def user(engine: AsyncEngine) -> UUID:
    return await new_shopper(engine)


@pytest.fixture
async def catalogue_restored(engine: AsyncEngine) -> AsyncIterator[None]:
    """All tests share one catalogue, so undo changes to the dish and restaurant used here."""
    yield
    await run(engine, update(Dish).where(Dish.id == FIRST.id).values(price=FIRST.price))
    await run(
        engine, update(Restaurant).where(Restaurant.id == FIRST.restaurant_id).values(is_open=True)
    )


async def add(shop: Shop, user: UUID, dish_id: str = FIRST.id, *args: Any, **kw: Any) -> CartView:
    return await cart.add_to_cart(shop.engine, user, dish_id, *args, speed_kmph=SPEED, **kw)


async def set_price(shop: Shop, price: int) -> None:
    await run(shop.engine, update(Dish).where(Dish.id == FIRST.id).values(price=price))


async def set_profile(shop: Shop, user: UUID, **values: Any) -> None:
    await run(shop.engine, update(Profile).where(Profile.user_id == user).values(**values))


async def previewed(shop: Shop, user: UUID) -> Preview:
    await add(shop, user)
    return await preview_order(shop, user)


async def order_count(shop: Shop, user: UUID) -> int:
    async with shop.engine.connect() as connection:
        query = select(func.count()).select_from(Order).where(Order.user_id == user)
        return (await connection.execute(query)).scalar_one()


async def cannot_place(shop: Shop, user: UUID, confirmation_id: str) -> ErrorCode:
    """The refusal must not create an order."""
    before = await order_count(shop, user)
    code = await refused(place_order(shop, user, confirmation_id))
    assert await order_count(shop, user) == before
    return code


# --- The normal path


async def test_preview_then_place(shop: Shop, user: UUID) -> None:
    await add(shop, user, FIRST.id, 2, stated(allergens=["mustard"], max_total=100_000))
    await add(shop, user, SECOND.id)
    preview = await preview_order(shop, user)
    assert preview.total == FIRST.price * 2 + SECOND.price
    assert preview.eta_minutes == preview.cart.eta_minutes
    assert not preview.needs_second_confirmation
    assert "mustard" in preview.warnings[0]
    assert await order_count(shop, user) == 0

    placed = await place_order(shop, user, preview.confirmation_id)
    order = placed.order
    assert placed.status == "placed"
    assert order is not None
    assert {(i.dish_id, i.name, i.unit_price, i.quantity) for i in order.items} == {
        (FIRST.id, FIRST.name, FIRST.price, 2),
        (SECOND.id, SECOND.name, SECOND.price, 1),
    }
    assert (order.total, order.address) == (preview.total, preview.address)
    assert (order.status, order.eta_minutes) == (OrderStatus.PLACED, preview.eta_minutes)

    # CART-16: allergens stay for the conversation, the price limit does not.
    after = await cart.view_cart(shop.engine, user, speed_kmph=SPEED)
    assert (after.items, after.restaurant) == ([], None)
    assert after.constraints.allergens == ["mustard"]
    assert after.constraints.max_total is None


async def test_chk_15_no_street_address_shows_the_city_centre(shop: Shop, user: UUID) -> None:
    assert "Bengaluru city centre" in (await previewed(shop, user)).address


async def test_chk_11_an_empty_cart_cannot_be_previewed(shop: Shop, user: UUID) -> None:
    assert await refused(preview_order(shop, user)) == ErrorCode.CART_EMPTY


# --- Ids that must not work


@pytest.mark.parametrize("bad", ["", "made-up", "\0", "x" * 5000, "' or 1=1 --"])
async def test_chk_01_invented_ids(shop: Shop, user: UUID, bad: str) -> None:
    await previewed(shop, user)
    assert await cannot_place(shop, user, bad) == ErrorCode.CONFIRMATION_INVALID


async def test_chk_02_another_users_id(shop: Shop, user: UUID) -> None:
    preview = await previewed(shop, user)
    thief = await new_shopper(shop.engine)
    await add(shop, thief)
    assert (
        await cannot_place(shop, thief, preview.confirmation_id) == ErrorCode.CONFIRMATION_INVALID
    )
    # The attempt does not spoil the owner's confirmation.
    assert (await place_order(shop, user, preview.confirmation_id)).status == "placed"


async def test_chk_03_expired_ids(shop: Shop, user: UUID) -> None:
    preview = await previewed(shop, user)
    await run(
        shop.engine,
        update(Confirmation)
        .where(Confirmation.id == preview.confirmation_id)
        .values(expires_at=func.now()),
    )
    assert await cannot_place(shop, user, preview.confirmation_id) == ErrorCode.CONFIRMATION_EXPIRED


async def test_chk_04_05_a_used_id_names_the_existing_order(shop: Shop, user: UUID) -> None:
    preview = await previewed(shop, user)
    placed = await place_order(shop, user, preview.confirmation_id)
    assert placed.order
    with pytest.raises(DomainError, match=placed.order.id) as caught:
        await place_order(shop, user, preview.confirmation_id)
    assert caught.value.problem.code == ErrorCode.CONFIRMATION_USED
    assert await order_count(shop, user) == 1


async def test_chk_09_a_new_preview_replaces_the_old_one(shop: Shop, user: UUID) -> None:
    first = await previewed(shop, user)
    second = await preview_order(shop, user)
    assert await cannot_place(shop, user, first.confirmation_id) == ErrorCode.CONFIRMATION_INVALID
    assert (await place_order(shop, user, second.confirmation_id)).status == "placed"


async def test_chk_10_an_old_id_cannot_order_a_rebuilt_cart(shop: Shop, user: UUID) -> None:
    old = await previewed(shop, user)
    await cart.clear_cart(shop.engine, user, speed_kmph=SPEED)
    await add(shop, user)
    assert await cannot_place(shop, user, old.confirmation_id) == ErrorCode.CART_CHANGED

    new = await preview_order(shop, user)
    await place_order(shop, user, new.confirmation_id)
    await add(shop, user)
    assert await cannot_place(shop, user, old.confirmation_id) == ErrorCode.CONFIRMATION_INVALID


# --- Changes after the preview


async def test_chk_07_08_12_cart_changes(shop: Shop, user: UUID) -> None:
    preview = await previewed(shop, user)
    await add(shop, user, SECOND.id)
    assert await cannot_place(shop, user, preview.confirmation_id) == ErrorCode.CART_CHANGED
    # Changing it back does not revive the confirmation.
    await cart.update_cart_item(shop.engine, user, SECOND.id, 0, speed_kmph=SPEED)
    assert await cannot_place(shop, user, preview.confirmation_id) == ErrorCode.CART_CHANGED


@pytest.mark.usefixtures("catalogue_restored")
async def test_chk_07_dat_07_price_changes(shop: Shop, user: UUID) -> None:
    preview = await previewed(shop, user)
    await set_price(shop, FIRST.price + 1)
    assert await cannot_place(shop, user, preview.confirmation_id) == ErrorCode.CART_CHANGED


@pytest.mark.parametrize("change", [{"address": "2 Church Street"}, {"lat": 12.95}])
async def test_chk_07_address_changes(shop: Shop, user: UUID, change: dict[str, Any]) -> None:
    preview = await previewed(shop, user)
    await set_profile(shop, user, **change)
    assert await cannot_place(shop, user, preview.confirmation_id) == ErrorCode.CART_CHANGED


async def test_chk_16_diet_17_a_stricter_profile(shop: Shop, user: UUID) -> None:
    await add(shop, user, PEANUT.id)
    preview = await preview_order(shop, user)
    await set_profile(shop, user, allergens=["peanut"])
    assert await cannot_place(shop, user, preview.confirmation_id) == ErrorCode.ALLERGEN_CONFLICT
    assert await refused(preview_order(shop, user)) == ErrorCode.ALLERGEN_CONFLICT


async def test_diet_16_a_flagged_dish_blocks_the_preview(shop: Shop, user: UUID) -> None:
    await add(shop, user, PEANUT.id)
    await add(shop, user, BESIDE_PEANUT.id, constraints=stated(allergens=["peanut"]))
    assert await refused(preview_order(shop, user)) == ErrorCode.ALLERGEN_CONFLICT


@pytest.mark.usefixtures("catalogue_restored")
async def test_cart_13_a_restaurant_that_closes(shop: Shop, user: UUID) -> None:
    preview = await previewed(shop, user)
    await run(
        shop.engine,
        update(Restaurant).where(Restaurant.id == FIRST.restaurant_id).values(is_open=False),
    )
    assert await cannot_place(shop, user, preview.confirmation_id) == ErrorCode.RESTAURANT_CLOSED
    assert await refused(preview_order(shop, user)) == ErrorCode.RESTAURANT_CLOSED


async def test_cart_14_moving_to_another_city(shop: Shop, user: UUID) -> None:
    await add(shop, user)
    await set_profile(shop, user, city=City.PUNE)
    assert await refused(preview_order(shop, user)) == ErrorCode.OUT_OF_AREA


# --- Budget and high value


@pytest.mark.usefixtures("catalogue_restored")
@pytest.mark.parametrize(("price", "quantity", "needed"), [(1000, 2, 1), (2001, 1, 2)])
async def test_bud_01_02_only_above_2000_needs_two(
    real_shop: Shop, user: UUID, price: int, quantity: int, needed: int
) -> None:
    await set_price(real_shop, price)
    await add(real_shop, user, FIRST.id, quantity)
    preview = await preview_order(real_shop, user)
    assert preview.needs_second_confirmation is (needed == 2)
    result = await place_order(real_shop, user, preview.confirmation_id)
    if needed == 2:
        assert (result.status, result.order) == ("confirmation_required", None)
        assert await order_count(real_shop, user) == 0
        assert result.confirmation_id
        # BUD-07: the first id is spent, and the message must not suggest an order exists.
        with pytest.raises(DomainError, match="did not place an order"):
            await place_order(real_shop, user, preview.confirmation_id)
        result = await place_order(real_shop, user, result.confirmation_id)
    assert result.status == "placed"
    assert await order_count(real_shop, user) == 1


async def asks_again(shop: Shop, user: UUID, quantity: int = 1, **limits: Any) -> Placement | None:
    await add(shop, user, FIRST.id, quantity, stated(**limits))
    preview = await preview_order(shop, user)
    result = await place_order(shop, user, preview.confirmation_id)
    return result if result.status == "confirmation_required" else None


async def test_bud_03_a_large_budget_does_not_lift_the_rule(engine: AsyncEngine) -> None:
    shop = Shop(engine, high_value_threshold=FIRST.price - 1)
    result = await asks_again(shop, await new_shopper(engine, budget=100_000))
    assert result
    assert "budget" not in result.message


async def test_bud_04_05_reasons_are_combined(engine: AsyncEngine) -> None:
    over_budget = await asks_again(
        Shop(engine, high_value_threshold=HIGH), await new_shopper(engine, budget=1)
    )
    assert over_budget
    assert "budget" in over_budget.message

    shop = Shop(engine, high_value_threshold=1)
    user = await new_shopper(engine, budget=1)
    both = await asks_again(shop, user)
    assert both
    assert both.confirmation_id
    assert "above ₹1" in both.message
    assert "budget of ₹1" in both.message
    assert (await place_order(shop, user, both.confirmation_id)).status == "placed"


async def test_bud_06_no_budget_is_not_a_budget_of_zero(shop: Shop, user: UUID) -> None:
    assert await asks_again(shop, user) is None


async def test_bud_09_a_stated_limit_applies_to_the_total(shop: Shop, user: UUID) -> None:
    other = await new_shopper(shop.engine)
    assert await asks_again(shop, other, 1, max_total=FIRST.price) is None
    assert await asks_again(shop, user, 2, max_total=FIRST.price)


async def test_bud_08_changes_between_the_two_confirmations(
    engine: AsyncEngine, user: UUID
) -> None:
    shop = Shop(engine, high_value_threshold=1)
    result = await asks_again(shop, user)
    assert result
    assert result.confirmation_id
    await add(shop, user)
    assert await cannot_place(shop, user, result.confirmation_id) == ErrorCode.CART_CHANGED


# --- Simultaneous calls. Repeated, because a race can pass by luck.


@pytest.mark.parametrize("_attempt", range(5))
async def test_chk_06_two_placements_make_one_order(shop: Shop, user: UUID, _attempt: int) -> None:
    preview = await previewed(shop, user)
    results = await asyncio.gather(
        *(place_order(shop, user, preview.confirmation_id) for _ in range(6)),
        return_exceptions=True,
    )
    errors = [r.problem.code for r in results if isinstance(r, DomainError)]
    assert errors == [ErrorCode.CONFIRMATION_USED] * 5
    assert await order_count(shop, user) == 1


@pytest.mark.parametrize("_attempt", range(5))
async def test_chk_06_second_confirmations_are_not_duplicated(
    engine: AsyncEngine, user: UUID, _attempt: int
) -> None:
    shop = Shop(engine, high_value_threshold=1)
    preview = await previewed(shop, user)
    results = await asyncio.gather(
        *(place_order(shop, user, preview.confirmation_id) for _ in range(4)),
        return_exceptions=True,
    )
    assert sum(isinstance(r, Placement) for r in results) == 1
    assert await order_count(shop, user) == 0


@pytest.mark.parametrize("_attempt", range(5))
async def test_chk_13_an_add_during_placement(shop: Shop, user: UUID, _attempt: int) -> None:
    preview = await previewed(shop, user)
    placed, added = await asyncio.gather(
        place_order(shop, user, preview.confirmation_id),
        add(shop, user, SECOND.id),
        return_exceptions=True,
    )
    assert isinstance(added, CartView)
    left = await cart.view_cart(shop.engine, user, speed_kmph=SPEED)
    # The added dish is never lost, whichever call goes first.
    assert SECOND.id in {item.dish_id for item in left.items}
    if isinstance(placed, Placement):
        assert len(left.items) == 1
        assert placed.order
        assert [i.dish_id for i in placed.order.items] == [FIRST.id]
        assert placed.order.total == preview.total
    else:
        assert isinstance(placed, DomainError)
        assert placed.problem.code == ErrorCode.CART_CHANGED
        assert await order_count(shop, user) == 0


@pytest.mark.usefixtures("catalogue_restored")
@pytest.mark.parametrize("_attempt", range(5))
async def test_a_price_change_during_placement(shop: Shop, user: UUID, _attempt: int) -> None:
    preview = await previewed(shop, user)
    placed, _ = await asyncio.gather(
        place_order(shop, user, preview.confirmation_id),
        set_price(shop, FIRST.price + 100),
        return_exceptions=True,
    )
    if isinstance(placed, Placement):
        assert placed.order
        assert placed.order.items[0].unit_price == FIRST.price
        assert placed.order.total == preview.total
    else:
        assert isinstance(placed, DomainError)
        assert placed.problem.code == ErrorCode.CART_CHANGED


async def test_chk_13_an_add_at_the_worst_moment_is_not_lost(
    shop: Shop, user: UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Starts the add after placement has read the cart, but before it empties it."""
    preview = await previewed(shop, user)
    adding: list[asyncio.Task[CartView]] = []

    async def slow_empty_cart(*args: Any) -> None:
        adding.append(asyncio.create_task(add(shop, user, SECOND.id)))
        await asyncio.sleep(0.5)
        await cart.empty_cart(*args)

    monkeypatch.setattr("twiggy.domain.checkout.empty_cart", slow_empty_cart)
    placed = await place_order(shop, user, preview.confirmation_id)
    assert placed.order
    assert [item.dish_id for item in placed.order.items] == [FIRST.id]
    assert [item.dish_id for item in (await adding[0]).items] == [SECOND.id]
    left = await cart.view_cart(shop.engine, user, speed_kmph=SPEED)
    assert [item.dish_id for item in left.items] == [SECOND.id]


async def test_chk_14_a_crash_leaves_no_trace(
    shop: Shop, user: UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    preview = await previewed(shop, user)

    async def crash(*_args: object) -> None:
        raise RuntimeError("power cut")

    with monkeypatch.context() as patch:
        patch.setattr("twiggy.domain.checkout.empty_cart", crash)
        with shop.events.subscribe(user) as queue, pytest.raises(RuntimeError):
            await place_order(shop, user, preview.confirmation_id)
        assert queue.empty()
    assert await order_count(shop, user) == 0
    assert (await place_order(shop, user, preview.confirmation_id)).status == "placed"
