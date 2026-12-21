import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import event, func, select, text, update
from sqlalchemy.ext.asyncio import AsyncEngine

from tests.integration.shoppers import FIRST, SPEED, new_shopper, refused, run
from twiggy import simulator
from twiggy.app import create_app
from twiggy.config import Settings
from twiggy.db.models import Dish, Order, Profile, Restaurant
from twiggy.domain import cart
from twiggy.domain.checkout import place_order, preview_order
from twiggy.domain.errors import DomainError, ErrorCode
from twiggy.domain.orders import OrderView, advance, cancel_order, next_due, track_order
from twiggy.domain.shop import Shop
from twiggy.domain.types import OrderStatus

LIFECYCLE = [s for s in OrderStatus if s != OrderStatus.CANCELLED]


@pytest.fixture
def shop(engine: AsyncEngine) -> Shop:
    return Shop(engine, speed_kmph=SPEED)


@pytest.fixture
async def user(engine: AsyncEngine) -> UUID:
    return await new_shopper(engine)


async def new_order(shop: Shop, user: UUID) -> OrderView:
    await cart.add_to_cart(shop.engine, user, FIRST.id, speed_kmph=SPEED)
    preview = await preview_order(shop, user)
    placed = await place_order(shop, user, preview.confirmation_id)
    assert placed.order
    return placed.order


async def set_order(shop: Shop, order: OrderView, **values: Any) -> None:
    await run(shop.engine, update(Order).where(Order.id == UUID(order.id)).values(**values))


async def pass_time(shop: Shop, order: OrderView, interval: str) -> None:
    """Makes the next step due earlier, as if this much time had passed."""
    earlier = Order.next_transition_at - text(f"interval '{interval}'")
    await set_order(shop, order, next_transition_at=earlier)


async def status_of(shop: Shop, order: OrderView) -> OrderStatus:
    async with shop.engine.connect() as connection:
        query = select(Order.status).where(Order.id == UUID(order.id))
        return (await connection.execute(query)).scalar_one()


@asynccontextmanager
async def simulating(shop: Shop) -> AsyncIterator[None]:
    task = asyncio.create_task(simulator.run(shop))
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


# --- Tracking


async def test_tracking_a_new_order(shop: Shop, user: UUID) -> None:
    order = await new_order(shop, user)
    tracked = (await track_order(shop, user, order.id)).order
    assert (tracked.status, tracked.can_cancel) == (OrderStatus.PLACED, True)
    assert [step.status for step in tracked.history] == [OrderStatus.PLACED]
    assert tracked.eta_minutes == order.eta_minutes


async def test_ord_05_overdue_steps_are_applied_in_order(shop: Shop, user: UUID) -> None:
    order = await new_order(shop, user)
    await pass_time(shop, order, "3 hours")
    with shop.events.subscribe(user) as queue:
        tracked = (await track_order(shop, user)).order
        announced = [queue.get_nowait().status for _ in range(queue.qsize())]
    assert tracked.status == OrderStatus.DELIVERED
    assert [step.status for step in tracked.history] == LIFECYCLE
    times = [step.at for step in tracked.history[1:]]
    assert times == sorted(times)
    assert announced == LIFECYCLE[1:]
    # ORD-09
    assert (tracked.eta_minutes, tracked.can_cancel) == (None, False)


async def test_ord_06_no_orders_yet(shop: Shop, user: UUID) -> None:
    assert await refused(track_order(shop, user)) == ErrorCode.NOT_FOUND


async def test_ord_07_13_the_latest_of_several_orders(shop: Shop, user: UUID) -> None:
    older, newer = await new_order(shop, user), await new_order(shop, user)
    tracked = await track_order(shop, user)
    assert tracked.order.id == newer.id
    assert tracked.other_active_order_ids == [older.id]
    await cancel_order(shop, user, older.id)
    assert (await track_order(shop, user)).other_active_order_ids == []


async def test_ord_08_other_users_orders_look_missing(shop: Shop, user: UUID) -> None:
    order = await new_order(shop, user)
    other = await new_shopper(shop.engine)
    for order_id in (order.id, str(uuid4()), "not-an-id", ""):
        assert await refused(track_order(shop, other, order_id)) == ErrorCode.NOT_FOUND
        assert await refused(cancel_order(shop, other, order_id)) == ErrorCode.NOT_FOUND
    assert await status_of(shop, order) == OrderStatus.PLACED


async def test_ord_10_11_12_later_changes_do_not_alter_an_order(shop: Shop, user: UUID) -> None:
    order = await new_order(shop, user)
    place = Restaurant.id == FIRST.restaurant_id
    try:
        await run(
            shop.engine,
            update(Dish).where(Dish.id == FIRST.id).values(name="New", price=1, prep_minutes=99),
        )
        await run(shop.engine, update(Restaurant).where(place).values(is_open=False))
        await run(
            shop.engine, update(Profile).where(Profile.user_id == user).values(address="Elsewhere")
        )
        assert (await track_order(shop, user, order.id)).order == order
        await pass_time(shop, order, "3 hours")
        assert (await track_order(shop, user)).order.status == OrderStatus.DELIVERED
    finally:
        await run(
            shop.engine,
            update(Dish)
            .where(Dish.id == FIRST.id)
            .values(name=FIRST.name, price=FIRST.price, prep_minutes=FIRST.prep_minutes),
        )
        await run(shop.engine, update(Restaurant).where(place).values(is_open=True))


# --- Cancelling


async def test_ord_01_03_cancelling_works_once(shop: Shop, user: UUID) -> None:
    order = await new_order(shop, user)
    with shop.events.subscribe(user) as queue:
        cancelled = await cancel_order(shop, user, order.id)
        assert queue.get_nowait().status == OrderStatus.CANCELLED
    assert (cancelled.status, cancelled.eta_minutes) == (OrderStatus.CANCELLED, None)
    with pytest.raises(DomainError, match="already cancelled"):
        await cancel_order(shop, user, order.id)
    # A cancelled order never moves again.
    await advance(shop, UUID(order.id))
    assert await status_of(shop, order) == OrderStatus.CANCELLED


async def test_ord_01_accepted_orders_can_be_cancelled(shop: Shop, user: UUID) -> None:
    order = await new_order(shop, user)
    await pass_time(shop, order, "30 seconds")
    assert (await track_order(shop, user)).order.status == OrderStatus.ACCEPTED
    assert (await cancel_order(shop, user, order.id)).status == OrderStatus.CANCELLED


async def test_ord_02_cancelling_too_late_uses_the_real_status(shop: Shop, user: UUID) -> None:
    """Preparation has started, although nothing has recorded it yet."""
    order = await new_order(shop, user)
    await pass_time(shop, order, "2 minutes")
    assert await status_of(shop, order) == OrderStatus.PLACED
    with pytest.raises(DomainError, match="PREPARING") as caught:
        await cancel_order(shop, user, order.id)
    assert caught.value.problem.code == ErrorCode.CANNOT_CANCEL
    assert await status_of(shop, order) == OrderStatus.PREPARING


@pytest.mark.parametrize("milliseconds", [0, 2, 4, 6, 8, 10, 15, 20, 30, 40])
async def test_ord_04_a_cancellation_racing_a_status_change(
    shop: Shop, user: UUID, milliseconds: int
) -> None:
    order = await new_order(shop, user)
    await set_order(
        shop,
        order,
        status=OrderStatus.ACCEPTED,
        next_transition_at=func.clock_timestamp() + text(f"interval '{milliseconds} ms'"),
    )

    async def kitchen() -> None:
        for _ in range(20):
            await advance(shop, UUID(order.id))

    cancelled, _ = await asyncio.gather(
        cancel_order(shop, user, order.id), kitchen(), return_exceptions=True
    )
    tracked = (await track_order(shop, user)).order
    steps = {step.status for step in tracked.history}
    if isinstance(cancelled, OrderView):
        assert tracked.status == OrderStatus.CANCELLED
        assert OrderStatus.PREPARING not in steps
    else:
        assert isinstance(cancelled, DomainError)
        assert cancelled.problem.code == ErrorCode.CANNOT_CANCEL
        assert tracked.status == OrderStatus.PREPARING
        assert OrderStatus.CANCELLED not in steps


async def test_dep_04_two_servers_do_not_repeat_a_step(shop: Shop, user: UUID) -> None:
    order = await new_order(shop, user)
    await pass_time(shop, order, "3 hours")
    await asyncio.gather(*(advance(shop, UUID(order.id)) for _ in range(6)))
    history = (await track_order(shop, user)).order.history
    assert [step.status for step in history] == LIFECYCLE


# --- The simulator


async def next_statuses(queue: "asyncio.Queue[Any]", count: int) -> list[OrderStatus]:
    async with asyncio.timeout(10):
        return [(await queue.get()).status for _ in range(count)]


async def test_an_order_is_delivered_without_manual_steps(
    seeded_database_url: str, engine: AsyncEngine, user: UUID
) -> None:
    """Runs the real app, about 3,000 times faster than real life."""
    settings = Settings.model_validate(
        {
            "database_url": seeded_database_url,
            "public_url": "http://localhost",
            "sim_speed": 3000,
        }
    )
    app = create_app(settings, web_dir=Path("missing"))
    async with app.router.lifespan_context(app):
        shop: Shop = app.state.shop
        with shop.events.subscribe(user) as queue:
            await new_order(shop, user)
            assert await next_statuses(queue, 5) == LIFECYCLE
        assert (await track_order(shop, user)).order.status == OrderStatus.DELIVERED


async def test_dep_03_a_restart_catches_up(shop: Shop, user: UUID) -> None:
    order = await new_order(shop, user)
    await pass_time(shop, order, "3 hours")
    with shop.events.subscribe(user) as queue:
        async with simulating(shop):
            assert await next_statuses(queue, 4) == LIFECYCLE[1:]


async def test_the_simulator_is_silent_without_orders(shop: Shop, user: UUID) -> None:
    await run(shop.engine, update(Order).values(next_transition_at=None))
    queries: list[str] = []
    event.listen(
        shop.engine.sync_engine,
        "before_cursor_execute",
        lambda _c, _cursor, statement, *_rest: queries.append(statement),
    )
    async with simulating(shop):
        await asyncio.sleep(0.5)
        first_look = len(queries)
        await asyncio.sleep(1.5)
        assert len(queries) == first_look > 0
        # A new order wakes it up again.
        order = await new_order(shop, user)
        await pass_time(shop, order, "3 hours")
        shop.events.activity.set()
        with shop.events.subscribe(user) as queue:
            await next_statuses(queue, 4)


async def test_the_simulator_survives_database_errors(
    shop: Shop, user: UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    real, failures = next_due, iter([ConnectionError(), ConnectionError()])

    async def flaky(shop: Shop) -> Any:
        if error := next(failures, None):
            raise error
        return await real(shop)

    monkeypatch.setattr("twiggy.simulator.next_due", flaky)
    monkeypatch.setattr(simulator, "_FIRST_RETRY_SECONDS", 0.01)
    order = await new_order(shop, user)
    await pass_time(shop, order, "3 hours")
    with shop.events.subscribe(user) as queue:
        async with simulating(shop):
            assert await next_statuses(queue, 4) == LIFECYCLE[1:]
