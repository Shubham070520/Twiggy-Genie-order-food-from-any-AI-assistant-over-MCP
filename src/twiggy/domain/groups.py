"""Group orders: friends open a link and add dishes to the host's cart.

A guest has no account. They give a name, a diet and allergies, and get a key that lets them add
dishes and take back their own, nothing else. Only the host can preview, confirm or see the
address.

Every guest's diet and allergies apply to the whole order. `load_shopper` adds them to the host's
own, so search, the cart, the preview and placing all follow them without knowing about groups.
They keep applying after the link expires, until the host orders or ends the group: food a guest
chose must never be checked against less than what they told us.

Every change locks the host's cart first, so nobody can join or add a dish halfway through an
order being placed.
"""

import secrets
from datetime import datetime, timedelta
from hashlib import sha256
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, Field
from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as upsert
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from twiggy.db import reading
from twiggy.db.models import GroupItem, GroupMember, GroupOrder
from twiggy.domain import cart, catalogue, errors
from twiggy.domain.allergens import is_known
from twiggy.domain.catalogue import DishFilters, DishView
from twiggy.domain.errors import DomainError, Problem
from twiggy.domain.guardrails import AllergenNames, untracked_allergen_warnings
from twiggy.domain.records import clean_id
from twiggy.domain.text import clean_name
from twiggy.domain.types import MAX_DISH_QUANTITY, Diet

LINK_LIFETIME = timedelta(hours=3)
MAX_GUESTS = 20

# --- Inputs


def _name(value: str) -> str:
    name = clean_name(value)
    if not name:
        raise ValueError("must contain letters or numbers")
    return name


def _short(values: tuple[str, ...]) -> tuple[str, ...]:
    # The host's assistant reads these, so there is no room for instructions. Names we know come
    # from our own list; only the rest is a guest's own text.
    own = [value for value in values if not is_known(value)]
    if len(own) > 3 or any(len(v) > 25 or len(v.split()) > 2 for v in own):
        raise ValueError("besides the listed ones, name up to 3 allergies in one or two words each")
    return values


PersonName = Annotated[str, Field(min_length=1, max_length=30), AfterValidator(_name)]


class NewGroup(BaseModel):
    host_name: PersonName


class Guest(BaseModel):
    name: PersonName
    diet: Diet
    allergens: Annotated[AllergenNames, AfterValidator(_short)] = ()


# --- Outputs


class AddedBy(BaseModel):
    dish_id: str
    name: str
    quantity: int


class HostView(BaseModel):
    """For the host. The token goes into the link they share."""

    token: str
    expires_at: datetime
    link_expired: bool
    guests: list[str]
    added: list[AddedBy]


class Joined(BaseModel):
    guest_key: str = Field(description="Shown once. Send it with every change.")


class GroupItemView(BaseModel):
    dish_id: str
    name: str
    unit_price: int
    quantity: int
    yours: int = Field(description="How many of these this guest added.")
    conflict: str | None


class GroupView(BaseModel):
    """What a guest sees. It never includes the address or any confirmation id."""

    status: Literal["open", "ordered", "ended", "expired"]
    host_name: str
    guests: list[str]
    joined: bool
    restaurant: str | None
    items: list[GroupItemView]
    total: int
    diet: Diet
    allergens: list[str]
    warnings: list[str] = Field(description="Allergies that menus do not label.")


class GroupMenu(BaseModel):
    restaurant: str | None = Field(description="Null until the host adds a first dish.")
    dishes: list[DishView]
    hidden_count: int


# --- Finding the group and the guest


def _hash(key: str) -> str:
    return sha256(key.encode()).hexdigest()


async def _find(connection: AsyncConnection, token: str) -> Any:
    row = (
        await connection.execute(
            select(
                GroupOrder.id,
                GroupOrder.host_id,
                GroupOrder.host_name,
                GroupOrder.ended_at,
                GroupOrder.ordered,
                (GroupOrder.expires_at <= func.clock_timestamp()).label("expired"),
            ).where(GroupOrder.token == token.replace("\0", ""))
        )
    ).one_or_none()
    if row is None:
        raise DomainError(errors.group_not_found())
    return row


def _status(group: Any) -> Literal["open", "ordered", "ended", "expired"]:
    if group.ordered:
        return "ordered"
    if group.ended_at is not None:
        return "ended"
    return "expired" if group.expired else "open"


async def _member_id(connection: AsyncConnection, group_id: UUID, key: str) -> UUID | None:
    if not key:
        return None
    return (
        await connection.execute(
            select(GroupMember.id).where(
                GroupMember.group_id == group_id, GroupMember.key_hash == _hash(key)
            )
        )
    ).scalar_one_or_none()


async def _names(connection: AsyncConnection, group_id: UUID) -> list[str]:
    found = await connection.scalars(
        select(GroupMember.name)
        .where(GroupMember.group_id == group_id)
        .order_by(GroupMember.joined_at, GroupMember.id)
    )
    return list(found)


async def _lock_open(connection: AsyncConnection, token: str) -> tuple[Any, UUID]:
    """Holds the host's cart, then checks that the group still takes changes."""
    host_id = (await _find(connection, token)).host_id
    cart_id = await cart.lock_cart(connection, host_id)
    group = await _find(connection, token)
    if _status(group) != "open":
        raise DomainError(errors.group_closed())
    return group, cart_id


async def _lock_as_guest(connection: AsyncConnection, token: str, key: str) -> tuple[Any, ...]:
    group, cart_id = await _lock_open(connection, token)
    member = await _member_id(connection, group.id, key)
    if member is None:
        raise DomainError(errors.join_first())
    return group, cart_id, member


# --- For the host


async def finish(connection: AsyncConnection, host_id: UUID, *, ordered: bool) -> None:
    """Ends the host's group, if there is one. The caller holds the cart lock."""
    await connection.execute(
        update(GroupOrder)
        .where(GroupOrder.host_id == host_id, GroupOrder.ended_at.is_(None))
        .values(ended_at=func.clock_timestamp(), ordered=ordered)
    )


async def start(engine: AsyncEngine, host_id: UUID, new: NewGroup) -> HostView:
    """A new link. Any earlier group ends, so an old link stops working."""
    async with engine.begin() as connection:
        await cart.lock_cart(connection, host_id)
        await finish(connection, host_id, ordered=False)
        await connection.execute(
            insert(GroupOrder).values(
                host_id=host_id,
                token=secrets.token_urlsafe(24),
                host_name=new.host_name,
                expires_at=func.clock_timestamp() + LINK_LIFETIME,
            )
        )
    group = await current(engine, host_id)
    assert group is not None  # noqa: S101 - it was just created
    return group


async def current(engine: AsyncEngine, host_id: UUID) -> HostView | None:
    async with reading(engine) as connection:
        row = (
            await connection.execute(
                select(
                    GroupOrder.id,
                    GroupOrder.token,
                    GroupOrder.expires_at,
                    (GroupOrder.expires_at <= func.clock_timestamp()).label("expired"),
                ).where(GroupOrder.host_id == host_id, GroupOrder.ended_at.is_(None))
            )
        ).one_or_none()
        if row is None:
            return None
        added = await connection.execute(
            select(GroupItem.dish_id, GroupMember.name, GroupItem.quantity)
            .join(GroupMember, GroupMember.id == GroupItem.member_id)
            .where(GroupMember.group_id == row.id)
            .order_by(GroupItem.dish_id, GroupMember.joined_at)
        )
        return HostView(
            token=row.token,
            expires_at=row.expires_at,
            link_expired=row.expired,
            guests=await _names(connection, row.id),
            added=[AddedBy(dish_id=a.dish_id, name=a.name, quantity=a.quantity) for a in added],
        )


async def end(engine: AsyncEngine, host_id: UUID) -> None:
    """The dishes stay in the cart, but only the host's own rules apply to it from now on."""
    async with engine.begin() as connection:
        await cart.lock_cart(connection, host_id)
        await finish(connection, host_id, ordered=False)


# --- For guests


async def join(engine: AsyncEngine, token: str, guest: Guest) -> Joined:
    key = secrets.token_urlsafe(24)
    async with engine.begin() as connection:
        group, _ = await _lock_open(connection, token)
        if len(await _names(connection, group.id)) >= MAX_GUESTS:
            raise DomainError(errors.group_full(MAX_GUESTS))
        await connection.execute(
            insert(GroupMember).values(
                group_id=group.id,
                key_hash=_hash(key),
                name=guest.name,
                diet=guest.diet,
                allergens=list(guest.allergens),
            )
        )
    return Joined(guest_key=key)


async def view(engine: AsyncEngine, token: str, key: str, *, speed_kmph: float) -> GroupView:
    async with reading(engine) as connection:
        group = await _find(connection, token)
        status = _status(group)
        member = await _member_id(connection, group.id, key)
        state = await cart.load_cart(connection, group.host_id)
        yours: dict[str, int] = {}
        if member is not None:
            rows = await connection.execute(
                select(GroupItem.dish_id, GroupItem.quantity).where(GroupItem.member_id == member)
            )
            yours = {row.dish_id: row.quantity for row in rows}
        names = await _names(connection, group.id)
    shown = cart.cart_view(state, speed_kmph)
    # A visitor who has not joined, or comes back later, learns nothing about the host's cart.
    visible = status == "open" and member is not None
    return GroupView(
        status=status,
        host_name=group.host_name,
        guests=names if member is not None else [],
        joined=member is not None,
        restaurant=shown.restaurant.name if visible and shown.restaurant else None,
        items=[
            GroupItemView(
                dish_id=item.dish_id,
                name=item.name,
                unit_price=item.unit_price,
                quantity=item.quantity,
                yours=min(yours.get(item.dish_id, 0), item.quantity),
                conflict=item.conflict.message if item.conflict else None,
            )
            for item in shown.items
            if visible
        ],
        total=shown.total if visible else 0,
        diet=shown.constraints.diet if visible else Diet.NONVEG,
        allergens=shown.constraints.allergens if visible else [],
        warnings=untracked_allergen_warnings(state.shopper.constraints) if visible else [],
    )


async def menu(
    engine: AsyncEngine, token: str, key: str, query: str, *, speed_kmph: float
) -> GroupMenu:
    """Dishes at the cart's restaurant that everyone in the group can eat."""
    async with reading(engine) as connection:
        group = await _find(connection, token)
        if _status(group) != "open":
            raise DomainError(errors.group_closed())
        if await _member_id(connection, group.id, key) is None:
            raise DomainError(errors.join_first())
        restaurant = (await cart.load_cart(connection, group.host_id)).restaurant
    if restaurant is None:
        return GroupMenu(restaurant=None, dishes=[], hidden_count=0)
    found = await catalogue.get_menu(
        engine, group.host_id, restaurant.id, DishFilters(query=query), speed_kmph=speed_kmph
    )
    return GroupMenu(
        restaurant=restaurant.name, dishes=found.dishes, hidden_count=found.hidden_count
    )


async def add_item(
    engine: AsyncEngine, token: str, key: str, dish_id: str, quantity: int, *, speed_kmph: float
) -> GroupView:
    cart.check_quantity(quantity, lowest=1)
    dish_id = clean_id(dish_id)
    async with engine.begin() as connection:
        group, cart_id, member = await _lock_as_guest(connection, token, key)
        state = await cart.load_cart(connection, group.host_id)
        if state.restaurant is None:
            raise DomainError(errors.group_needs_restaurant())
        result = await cart.add_dish(connection, cart_id, state, dish_id, quantity)
        if isinstance(result, Problem):
            raise DomainError(result)
        await connection.execute(
            upsert(GroupItem)
            .values(cart_id=cart_id, dish_id=dish_id, member_id=member, quantity=quantity)
            .on_conflict_do_update(
                index_elements=[GroupItem.cart_id, GroupItem.dish_id, GroupItem.member_id],
                set_={"quantity": func.least(GroupItem.quantity + quantity, MAX_DISH_QUANTITY)},
            )
        )
    return await view(engine, token, key, speed_kmph=speed_kmph)


async def remove_item(
    engine: AsyncEngine, token: str, key: str, dish_id: str, *, speed_kmph: float
) -> GroupView:
    """Takes back everything this guest added of one dish. Others' portions stay."""
    dish_id = clean_id(dish_id)
    async with engine.begin() as connection:
        group, cart_id, member = await _lock_as_guest(connection, token, key)
        mine = (
            await connection.execute(
                delete(GroupItem)
                .where(
                    GroupItem.cart_id == cart_id,
                    GroupItem.dish_id == dish_id,
                    GroupItem.member_id == member,
                )
                .returning(GroupItem.quantity)
            )
        ).scalar_one_or_none()
        if mine is None:
            raise DomainError(errors.not_yours())
        state = await cart.load_cart(connection, group.host_id)
        left = max(state.quantity_of(dish_id) - mine, 0)
        await cart.set_dish(connection, cart_id, state, dish_id, left)
    return await view(engine, token, key, speed_kmph=speed_kmph)
