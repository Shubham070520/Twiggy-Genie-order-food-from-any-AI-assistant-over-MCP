"""Preview, confirm, place. No order exists without a confirmation of exactly this cart.

A confirmation id is random, works once, belongs to one user and expires. ARCHITECTURE.md,
section 8, explains the flow.
"""

import hashlib
import json
import secrets
from datetime import datetime, timedelta
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy import func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncConnection

from twiggy.db.models import (
    Cart,
    CartItem,
    Confirmation,
    Dish,
    Order,
    OrderEvent,
    OrderItem,
    Profile,
    Restaurant,
)
from twiggy.domain import errors, eta, groups
from twiggy.domain.cart import (
    CartState,
    CartView,
    cart_problems,
    cart_view,
    empty_cart,
    load_cart,
    lock_cart,
    over_limits,
)
from twiggy.domain.errors import DomainError
from twiggy.domain.order_flow import next_transition_at
from twiggy.domain.orders import OrderView, database_now, load_order
from twiggy.domain.shop import OrderChange, Shop
from twiggy.domain.types import OrderStatus

# --- Outputs


class Preview(BaseModel):
    confirmation_id: str = Field(description="Send this to place_order after the user says yes.")
    expires_at: datetime
    cart: CartView
    total: int
    eta_minutes: int
    address: str
    warnings: list[str] = Field(description="Show these to the user before asking.")
    needs_second_confirmation: bool


class Placement(BaseModel):
    status: Literal["placed", "confirmation_required"]
    message: str
    order: OrderView | None = None
    confirmation_id: str | None = Field(
        None, description="A new id, set when the user must confirm once more."
    )
    reasons: list[str] = Field(
        default_factory=list[str], description="Why the user must confirm once more."
    )
    expires_at: datetime | None = None


# --- Rules


def cart_hash(state: CartState) -> str:
    """Identifies exactly what the user was shown.

    The version makes a cart that was changed and changed back count as different. Profile diet and
    allergens are left out because they are checked again at placement, with a clearer error.
    """
    shopper = state.shopper
    content = {
        "version": state.version,
        "restaurant": state.restaurant and state.restaurant.id,
        "lines": sorted([line.dish.id, line.quantity, line.dish.price] for line in state.lines),
        "address": [shopper.address, *shopper.location],
        "stated": shopper.stated.model_dump(mode="json"),
    }
    return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()


def second_confirmation_reasons(state: CartState, high_value_threshold: int) -> list[str]:
    reasons = over_limits(state)
    if state.total > high_value_threshold:
        reasons.insert(0, f"The total of ₹{state.total} is above ₹{high_value_threshold}.")
    return reasons


# --- Confirmations


async def _new_confirmation(
    connection: AsyncConnection, shop: Shop, user_id: UUID, state: CartState, stage: int
) -> tuple[str, datetime]:
    """Replaces every earlier unused confirmation, so only the latest can place an order."""
    now = await database_now(connection)
    await connection.execute(
        update(Confirmation)
        .where(
            Confirmation.user_id == user_id,
            Confirmation.consumed_at.is_(None),
            Confirmation.superseded_at.is_(None),
        )
        .values(superseded_at=now)
    )
    confirmation_id = secrets.token_urlsafe(24)
    expires_at = now + timedelta(seconds=shop.confirmation_ttl_seconds)
    await connection.execute(
        insert(Confirmation).values(
            id=confirmation_id,
            user_id=user_id,
            cart_hash=cart_hash(state),
            total=state.total,
            stage=stage,
            created_at=now,
            expires_at=expires_at,
        )
    )
    return confirmation_id, expires_at


async def _usable_confirmation(
    connection: AsyncConnection, user_id: UUID, confirmation_id: str
) -> Any:
    """Locks the confirmation and returns it, or explains why it cannot be used."""
    row = (
        await connection.execute(
            select(
                Confirmation.id,
                Confirmation.cart_hash,
                Confirmation.stage,
                Confirmation.consumed_at,
                Confirmation.superseded_at,
                (Confirmation.expires_at <= func.clock_timestamp()).label("expired"),
            )
            .where(
                Confirmation.id == confirmation_id.replace("\0", "").strip(),
                Confirmation.user_id == user_id,
            )
            .with_for_update()
        )
    ).one_or_none()
    if row is None:
        raise DomainError(errors.confirmation_invalid())
    # Checked before expiry, so a client that lost our reply still learns about its order.
    if row.consumed_at is not None:
        order_id = (
            await connection.execute(select(Order.id).where(Order.confirmation_id == row.id))
        ).scalar_one_or_none()
        raise DomainError(errors.confirmation_used(str(order_id) if order_id else None))
    if row.superseded_at is not None:
        raise DomainError(errors.confirmation_invalid())
    if row.expired:
        raise DomainError(errors.confirmation_expired())
    return row


async def _consume(connection: AsyncConnection, confirmation_id: str) -> None:
    await connection.execute(
        update(Confirmation)
        .where(Confirmation.id == confirmation_id)
        .values(consumed_at=func.clock_timestamp())
    )


async def _hold_everything_checked(
    connection: AsyncConnection, user_id: UUID, cart_id: UUID
) -> None:
    """Stops the profile, restaurant and prices from changing between the checks and the order."""
    await connection.execute(
        select(Profile.user_id).where(Profile.user_id == user_id).with_for_update(read=True)
    )
    await connection.execute(
        select(Restaurant.id)
        .join(Cart, Cart.restaurant_id == Restaurant.id)
        .where(Cart.id == cart_id)
        .with_for_update(read=True, of=Restaurant)
    )
    await connection.execute(
        select(Dish.id)
        .join(CartItem, CartItem.dish_id == Dish.id)
        .where(CartItem.cart_id == cart_id)
        .order_by(Dish.id)
        .with_for_update(read=True, of=Dish)
    )


# --- Services


async def preview_order(shop: Shop, user_id: UUID) -> Preview:
    """Checks the cart and issues a confirmation id. Nothing is ordered."""
    async with shop.engine.begin() as connection:
        await lock_cart(connection, user_id)
        state = await load_cart(connection, user_id)
        if not state.lines:
            raise DomainError(errors.cart_empty())
        if problems := cart_problems(state):
            raise DomainError(problems[0])
        confirmation_id, expires_at = await _new_confirmation(
            connection, shop, user_id, state, stage=1
        )
    cart = cart_view(state, shop.speed_kmph)
    assert cart.eta_minutes is not None  # noqa: S101 - carts from other cities were refused above
    reasons = second_confirmation_reasons(state, shop.high_value_threshold)
    return Preview(
        confirmation_id=confirmation_id,
        expires_at=expires_at,
        cart=cart,
        total=cart.total,
        eta_minutes=cart.eta_minutes,
        address=state.shopper.address,
        warnings=[*reasons, *(w for w in cart.warnings if w not in reasons)],
        needs_second_confirmation=bool(reasons),
    )


async def place_order(shop: Shop, user_id: UUID, confirmation_id: str) -> Placement:
    """Places the previewed order, or asks for a second confirmation if it is expensive.

    Everything happens in one transaction. The cart is locked first, so two calls run one after
    the other and the second finds the confirmation already used.
    """
    async with shop.engine.begin() as connection:
        cart_id = await lock_cart(connection, user_id)
        confirmation = await _usable_confirmation(connection, user_id, confirmation_id)
        await _hold_everything_checked(connection, user_id, cart_id)
        state = await load_cart(connection, user_id)
        if cart_hash(state) != confirmation.cart_hash:
            raise DomainError(errors.cart_changed())
        if problems := cart_problems(state):
            raise DomainError(problems[0])

        reasons = second_confirmation_reasons(state, shop.high_value_threshold)
        await _consume(connection, confirmation.id)
        if reasons and confirmation.stage == 1:
            second_id, expires_at = await _new_confirmation(
                connection, shop, user_id, state, stage=2
            )
            return Placement(
                status="confirmation_required",
                message=f"No order was placed yet. {' '.join(reasons)} Tell the user, ask them to "
                "confirm once more, and only then call place_order with the new confirmation id.",
                confirmation_id=second_id,
                expires_at=expires_at,
                reasons=reasons,
            )
        change = await _create_order(connection, shop, user_id, confirmation.id, state)
        await empty_cart(connection, cart_id, state.shopper.stated)
        await groups.finish(connection, user_id, ordered=True)
        order = await load_order(connection, change.order_id, shop.sim_speed)
    shop.events.publish([change])
    return Placement(status="placed", message="The order was placed.", order=order)


async def _create_order(
    connection: AsyncConnection,
    shop: Shop,
    user_id: UUID,
    confirmation_id: str,
    state: CartState,
) -> OrderChange:
    """Copies names, prices, times and the address, so later changes do not alter the order."""
    assert state.restaurant is not None  # noqa: S101 - a cart with dishes always has one
    now = await database_now(connection)
    prep = max(line.dish.prep_minutes for line in state.lines)
    travel = eta.travel_minutes(state.shopper.location, state.restaurant.location, shop.speed_kmph)
    lat, lng = state.shopper.location
    status = OrderStatus.PLACED
    order_id = (
        await connection.execute(
            insert(Order)
            .values(
                user_id=user_id,
                restaurant_id=state.restaurant.id,
                confirmation_id=confirmation_id,
                status=status,
                total=state.total,
                address=state.shopper.address,
                lat=lat,
                lng=lng,
                prep_minutes=prep,
                travel_minutes=travel,
                placed_at=now,
                next_transition_at=next_transition_at(status, now, prep, travel, shop.sim_speed),
            )
            .returning(Order.id)
        )
    ).scalar_one()
    await connection.execute(
        insert(OrderItem),
        [
            {
                "order_id": order_id,
                "dish_id": line.dish.id,
                "name": line.dish.name,
                "unit_price": line.dish.price,
                "quantity": line.quantity,
            }
            for line in state.lines
        ],
    )
    await connection.execute(insert(OrderEvent).values(order_id=order_id, status=status, at=now))
    return OrderChange(user_id, order_id, status, now)
