"""What checkout and orders need: the database, the limits, and a way to announce changes."""

import asyncio
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncEngine

from twiggy.domain.types import OrderStatus

# A reader this far behind refetches the order, so losing the oldest events does no harm.
_MAX_WAITING_EVENTS = 100


@dataclass(frozen=True)
class OrderChange:
    user_id: UUID
    order_id: UUID
    status: OrderStatus
    at: datetime


class OrderEvents:
    """Announces status changes within this process. Each user sees only their own."""

    def __init__(self) -> None:
        self._queues: dict[UUID, set[asyncio.Queue[OrderChange]]] = defaultdict(set)
        # Set on every change, so the simulator can sleep while there are no orders.
        self.activity = asyncio.Event()

    def publish(self, changes: list[OrderChange]) -> None:
        """Call only after the transaction commits, or a rollback would announce a lie."""
        for change in changes:
            for queue in self._queues.get(change.user_id, ()):
                if queue.full():
                    queue.get_nowait()
                queue.put_nowait(change)
        if changes:
            self.activity.set()

    def subscribers(self, user_id: UUID) -> int:
        return len(self._queues.get(user_id, ()))

    @contextmanager
    def subscribe(self, user_id: UUID) -> Iterator[asyncio.Queue[OrderChange]]:
        queue: asyncio.Queue[OrderChange] = asyncio.Queue(_MAX_WAITING_EVENTS)
        self._queues[user_id].add(queue)
        try:
            yield queue
        finally:
            self._queues[user_id].discard(queue)
            if not self._queues[user_id]:
                del self._queues[user_id]


@dataclass(frozen=True)
class Shop:
    engine: AsyncEngine
    speed_kmph: float = 20
    high_value_threshold: int = 2000
    confirmation_ttl_seconds: int = 600
    sim_speed: float = 1
    events: OrderEvents = field(default_factory=OrderEvents)
