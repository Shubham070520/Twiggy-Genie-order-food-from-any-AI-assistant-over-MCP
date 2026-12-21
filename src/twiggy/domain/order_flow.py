"""The order lifecycle as pure functions: what comes next, and when.

Times add up to the ETA shown at checkout. SIM_SPEED makes them pass faster in real time.
"""

from datetime import datetime, timedelta
from math import ceil

from twiggy.domain.types import OrderStatus

NEXT_STATUS = {
    OrderStatus.PLACED: OrderStatus.ACCEPTED,
    OrderStatus.ACCEPTED: OrderStatus.PREPARING,
    OrderStatus.PREPARING: OrderStatus.OUT_FOR_DELIVERY,
    OrderStatus.OUT_FOR_DELIVERY: OrderStatus.DELIVERED,
}
CANCELLABLE = (OrderStatus.PLACED, OrderStatus.ACCEPTED)

_PLACED_SECONDS = 30
_ACCEPTED_SECONDS = 30


def _seconds_in(status: OrderStatus, prep_minutes: int, travel_minutes: int) -> int:
    match status:
        case OrderStatus.PLACED:
            return _PLACED_SECONDS
        case OrderStatus.ACCEPTED:
            return _ACCEPTED_SECONDS
        case OrderStatus.PREPARING:
            # The waiting time above is part of the preparation time in the ETA.
            return max(0, prep_minutes * 60 - _PLACED_SECONDS - _ACCEPTED_SECONDS)
        case OrderStatus.OUT_FOR_DELIVERY:
            return travel_minutes * 60
        case OrderStatus.DELIVERED | OrderStatus.CANCELLED:
            return 0


def next_transition_at(
    status: OrderStatus, since: datetime, prep_minutes: int, travel_minutes: int, sim_speed: float
) -> datetime | None:
    """When an order leaves this status, or None if it is finished."""
    if status not in NEXT_STATUS:
        return None
    return since + timedelta(seconds=_seconds_in(status, prep_minutes, travel_minutes) / sim_speed)


def remaining_minutes(
    status: OrderStatus,
    leaves_at: datetime | None,
    now: datetime,
    prep_minutes: int,
    travel_minutes: int,
    sim_speed: float,
) -> int | None:
    """Minutes until delivery on the simulated clock, or None if the order is finished."""
    if leaves_at is None or status not in NEXT_STATUS:
        return None
    seconds = max(0.0, (leaves_at - now).total_seconds()) * sim_speed
    later = NEXT_STATUS[status]
    while later in NEXT_STATUS:
        seconds += _seconds_in(later, prep_minutes, travel_minutes)
        later = NEXT_STATUS[later]
    # Rounding absorbs microseconds, which would otherwise add a minute.
    return ceil(round(seconds) / 60)
