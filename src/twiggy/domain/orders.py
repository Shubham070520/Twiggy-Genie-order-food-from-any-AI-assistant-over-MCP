"""Tracking, cancelling and advancing orders.

Every status change is an UPDATE that names the old status. If two changes race, one wins and the
other finds nothing to update.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy import ColumnElement, func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncConnection

from twiggy.db import reading
from twiggy.db.models import Order, OrderEvent, OrderItem, Restaurant
from twiggy.domain import errors
from twiggy.domain.errors import DomainError
from twiggy.domain.order_flow import (
    CANCELLABLE,
    NEXT_STATUS,
    next_transition_at,
    remaining_minutes,
)
from twiggy.domain.shop import OrderChange, Shop
from twiggy.domain.text import clean_name
from twiggy.domain.types import OrderStatus

_BATCH = 100

# --- Outputs


class OrderItemView(BaseModel):
    dish_id: str
    name: str
    unit_price: int
    quantity: int
    line_total: int


class OrderStep(BaseModel):
    status: OrderStatus
    at: datetime


class OrderView(BaseModel):
    id: str
    status: OrderStatus
    restaurant_id: str
    restaurant_name: str
    items: list[OrderItemView]
    total: int
    address: str
    history: list[OrderStep]
    eta_minutes: int | None = Field(description="Minutes until delivery. Null once finished.")
    can_cancel: bool


class OrderSummary(BaseModel):
    id: str
    status: OrderStatus
    restaurant_name: str
    total: int
    placed_at: datetime


class Tracking(BaseModel):
    order: OrderView
    other_active_order_ids: list[str] = Field(
        description="The user's other orders that are still on their way."
    )


# --- Reading


async def database_now(connection: AsyncConnection) -> datetime:
    """One clock for every server."""
    now: datetime = (await connection.execute(select(func.clock_timestamp()))).scalar_one()
    return now


async def load_order(connection: AsyncConnection, order_id: UUID, sim_speed: float) -> OrderView:
    row = (
        await connection.execute(
            select(
                Order.id,
                Order.status,
                Order.restaurant_id,
                Order.total,
                Order.address,
                Order.prep_minutes,
                Order.travel_minutes,
                Order.next_transition_at,
                Restaurant.name.label("restaurant_name"),
                func.clock_timestamp().label("now"),
            )
            .join(Restaurant, Restaurant.id == Order.restaurant_id)
            .where(Order.id == order_id)
        )
    ).one()
    items = await connection.execute(
        select(OrderItem.dish_id, OrderItem.name, OrderItem.unit_price, OrderItem.quantity)
        .where(OrderItem.order_id == order_id)
        .order_by(OrderItem.dish_id)
    )
    history = await connection.execute(
        select(OrderEvent.status, OrderEvent.at)
        .where(OrderEvent.order_id == order_id)
        .order_by(OrderEvent.id)
    )
    return OrderView(
        id=str(row.id),
        status=row.status,
        restaurant_id=row.restaurant_id,
        restaurant_name=clean_name(row.restaurant_name),
        items=[
            OrderItemView(
                dish_id=item.dish_id,
                name=item.name,
                unit_price=item.unit_price,
                quantity=item.quantity,
                line_total=item.unit_price * item.quantity,
            )
            for item in items
        ],
        total=row.total,
        address=row.address,
        history=[OrderStep(status=step.status, at=step.at) for step in history],
        eta_minutes=remaining_minutes(
            row.status,
            row.next_transition_at,
            row.now,
            row.prep_minutes,
            row.travel_minutes,
            sim_speed,
        ),
        can_cancel=row.status in CANCELLABLE,
    )


async def _find(connection: AsyncConnection, user_id: UUID, order_id: str | None) -> UUID:
    """The user's own order, or their latest. Another user's order looks like a missing one."""
    query = select(Order.id).where(Order.user_id == user_id)
    if order_id is not None:
        try:
            query = query.where(Order.id == UUID(order_id.strip()))
        except ValueError:
            raise DomainError(errors.order_not_found()) from None
    query = query.order_by(Order.placed_at.desc(), Order.id).limit(1)
    found = (await connection.execute(query)).scalar_one_or_none()
    if found is None:
        raise DomainError(errors.order_not_found())
    return found


# --- Changing status


async def _change_status(
    connection: AsyncConnection,
    order_id: UUID,
    allowed: Sequence[OrderStatus],
    new: OrderStatus,
    at: datetime,
    next_at: datetime | None,
) -> OrderChange | None:
    """Moves the order and records it, or returns None if the order was not in that status."""
    user_id = (
        await connection.execute(
            update(Order)
            .where(Order.id == order_id, Order.status.in_(allowed))
            .values(status=new, next_transition_at=next_at)
            .returning(Order.user_id)
        )
    ).scalar_one_or_none()
    if user_id is None:
        return None
    await connection.execute(insert(OrderEvent).values(order_id=order_id, status=new, at=at))
    return OrderChange(user_id, order_id, new, at)


async def advance(shop: Shop, order_id: UUID) -> None:
    """Applies every step that is due, each recorded at the time it was due."""
    changes: list[OrderChange] = []
    async with shop.engine.begin() as connection:
        row = (
            await connection.execute(
                select(
                    Order.status, Order.next_transition_at, Order.prep_minutes, Order.travel_minutes
                )
                .where(Order.id == order_id)
                .with_for_update()
            )
        ).one_or_none()
        if row is None:
            return
        now = await database_now(connection)
        status, due = row.status, row.next_transition_at
        while due is not None and due <= now:
            new = NEXT_STATUS[status]
            after = next_transition_at(
                new, due, row.prep_minutes, row.travel_minutes, shop.sim_speed
            )
            change = await _change_status(connection, order_id, [status], new, due, after)
            if change is None:
                break
            changes.append(change)
            status, due = new, after
    shop.events.publish(changes)


async def _orders_due(
    connection: AsyncConnection, where: ColumnElement[bool] | None = None
) -> list[UUID]:
    query = select(Order.id).where(Order.next_transition_at <= func.clock_timestamp())
    if where is not None:
        query = query.where(where)
    query = query.order_by(Order.next_transition_at).limit(_BATCH)
    return list((await connection.execute(query)).scalars())


@dataclass(frozen=True)
class NextDue:
    order_ids: list[UUID]
    seconds: float | None  # Until the next step, or None if no order is active.


async def next_due(shop: Shop) -> NextDue:
    async with reading(shop.engine) as connection:
        order_ids = await _orders_due(connection)
        seconds = (
            await connection.execute(
                select(
                    func.extract(
                        "epoch", func.min(Order.next_transition_at) - func.clock_timestamp()
                    )
                )
            )
        ).scalar_one()
    return NextDue(order_ids, None if seconds is None else float(seconds))


# --- Services


async def track_order(shop: Shop, user_id: UUID, order_id: str | None = None) -> Tracking:
    """The given order, or the latest. Applies overdue steps first, so it is never stale."""
    async with reading(shop.engine) as connection:
        found = await _find(connection, user_id, order_id)
    await advance(shop, found)
    async with reading(shop.engine) as connection:
        active = await connection.execute(
            select(Order.id)
            .where(
                Order.user_id == user_id,
                Order.id != found,
                # An overdue last step means it has been delivered but not recorded yet.
                ~(
                    (Order.status == OrderStatus.OUT_FOR_DELIVERY)
                    & (Order.next_transition_at <= func.clock_timestamp())
                ),
                Order.next_transition_at.is_not(None),
            )
            .order_by(Order.placed_at.desc())
        )
        return Tracking(
            order=await load_order(connection, found, shop.sim_speed),
            other_active_order_ids=[str(other) for other in active.scalars()],
        )


async def list_orders(shop: Shop, user_id: UUID, limit: int = 50) -> list[OrderSummary]:
    """The user's orders, newest first. Statuses may lag until each order is tracked."""
    async with reading(shop.engine) as connection:
        rows = await connection.execute(
            select(Order.id, Order.status, Order.total, Order.placed_at, Restaurant.name)
            .join(Restaurant, Restaurant.id == Order.restaurant_id)
            .where(Order.user_id == user_id)
            .order_by(Order.placed_at.desc(), Order.id)
            .limit(limit)
        )
        return [
            OrderSummary(
                id=str(row.id),
                status=row.status,
                restaurant_name=clean_name(row.name),
                total=row.total,
                placed_at=row.placed_at,
            )
            for row in rows
        ]


async def cancel_order(shop: Shop, user_id: UUID, order_id: str) -> OrderView:
    async with reading(shop.engine) as connection:
        found = await _find(connection, user_id, order_id)
    # In its own transaction, so that a refused cancellation does not undo these steps.
    await advance(shop, found)
    async with shop.engine.begin() as connection:
        change = await _change_status(
            connection,
            found,
            CANCELLABLE,
            OrderStatus.CANCELLED,
            await database_now(connection),
            None,
        )
        order = await load_order(connection, found, shop.sim_speed)
    if change is None:
        raise DomainError(errors.cannot_cancel(order.status))
    shop.events.publish([change])
    return order
