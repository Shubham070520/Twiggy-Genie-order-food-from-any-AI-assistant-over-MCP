import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from twiggy.domain.order_flow import NEXT_STATUS, next_transition_at, remaining_minutes
from twiggy.domain.shop import OrderChange, OrderEvents
from twiggy.domain.types import OrderStatus

START = datetime(2026, 1, 1, 12, tzinfo=UTC)


@pytest.mark.parametrize("sim_speed", [1, 60, 0.5])
@pytest.mark.parametrize(("prep", "travel"), [(10, 0), (25, 12), (30, 40)])
def test_an_order_arrives_exactly_at_its_eta(prep: int, travel: int, sim_speed: float) -> None:
    status, now = OrderStatus.PLACED, START
    seen = [status]
    while (leaves := next_transition_at(status, now, prep, travel, sim_speed)) is not None:
        status, now = NEXT_STATUS[status], leaves
        seen.append(status)
    assert seen == [s for s in OrderStatus if s != OrderStatus.CANCELLED]
    assert (now - START).total_seconds() == pytest.approx((prep + travel) * 60 / sim_speed)


def test_remaining_time_counts_down_on_the_simulated_clock() -> None:
    leaves = next_transition_at(OrderStatus.PLACED, START, 20, 10, 60)

    def left(status: OrderStatus, at: datetime | None, now: datetime) -> int | None:
        return remaining_minutes(status, at, now, 20, 10, 60)

    assert left(OrderStatus.PLACED, leaves, START) == 30
    assert left(OrderStatus.OUT_FOR_DELIVERY, START + timedelta(seconds=5), START) == 5


def test_ord_09_no_remaining_time_when_finished_and_never_negative() -> None:
    late = START + timedelta(hours=1)
    assert remaining_minutes(OrderStatus.OUT_FOR_DELIVERY, START, late, 20, 10, 1) == 0
    for status in (OrderStatus.DELIVERED, OrderStatus.CANCELLED):
        assert remaining_minutes(status, None, START, 20, 10, 1) is None
        assert next_transition_at(status, START, 20, 10, 1) is None


async def test_web_09_events_reach_only_their_own_user() -> None:
    events, me, other = OrderEvents(), uuid4(), uuid4()
    mine = OrderChange(me, uuid4(), OrderStatus.PLACED, START)
    with events.subscribe(me) as my_queue, events.subscribe(other) as other_queue:
        events.publish([mine])
        assert my_queue.get_nowait() == mine
        assert other_queue.empty()
    events.publish([mine])
    assert my_queue.empty()


async def test_a_slow_reader_loses_the_oldest_events_only() -> None:
    events, me = OrderEvents(), uuid4()
    changes = [
        OrderChange(me, uuid4(), OrderStatus.PLACED, START + timedelta(seconds=n))
        for n in range(150)
    ]
    with events.subscribe(me) as queue:
        events.publish(changes)
        kept = [queue.get_nowait() for _ in range(queue.qsize())]
    assert kept == changes[-len(kept) :]
    assert isinstance(events.activity, asyncio.Event)
    assert events.activity.is_set()
