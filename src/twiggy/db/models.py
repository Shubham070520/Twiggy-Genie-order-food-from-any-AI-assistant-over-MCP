"""Every table. ARCHITECTURE.md, section 5, explains the design."""

from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    MetaData,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from twiggy.domain.types import (
    MAX_DISH_QUANTITY,
    Allergen,
    City,
    Diet,
    MessageRole,
    OrderStatus,
    TokenKind,
    VegType,
)


def _one_of(kind: type[StrEnum], name: str) -> Enum:
    """Text with a CHECK constraint, which is easier to change later than a Postgres enum."""
    return Enum(
        kind,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=32,
        values_callable=lambda members: [member.value for member in members],
    )


_TRACKED = ", ".join(f"'{allergen}'" for allergen in Allergen)


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_N_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s",
            "pk": "pk_%(table_name)s",
        }
    )
    type_annotation_map = {  # noqa: RUF012
        str: Text,
        datetime: DateTime(timezone=True),
        list[str]: ARRAY(Text),
        dict[str, Any]: JSONB,
    }


# --- Catalogue: written only by the seed script


class CityRow(Base):
    """The centre of each city's restaurants, used when a user has no exact location."""

    __tablename__ = "cities"

    name: Mapped[City] = mapped_column(_one_of(City, "name"), primary_key=True)
    lat: Mapped[float]
    lng: Mapped[float]


class Restaurant(Base):
    __tablename__ = "restaurants"
    __table_args__ = (
        CheckConstraint("rating between 0 and 5", "rating"),
        CheckConstraint("price_band between 1 and 4", "price_band"),
    )

    id: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]
    city: Mapped[City] = mapped_column(ForeignKey("cities.name"), index=True)
    cuisine: Mapped[str]
    description: Mapped[str] = mapped_column(
        comment="Untrusted. Never send to a model; some rows contain prompt injections."
    )
    lat: Mapped[float]
    lng: Mapped[float]
    rating: Mapped[float]
    open_hours: Mapped[str] = mapped_column(comment="Display only; is_open decides.")
    is_open: Mapped[bool]
    price_band: Mapped[int]


class Dish(Base):
    __tablename__ = "dishes"
    __table_args__ = (
        CheckConstraint("price > 0", "price"),
        CheckConstraint("spice_level between 0 and 5", "spice_level"),
        CheckConstraint("prep_minutes > 0", "prep_minutes"),
        CheckConstraint("rating between 0 and 5", "rating"),
        CheckConstraint(f"allergens <@ array[{_TRACKED}]", "allergens"),
    )

    id: Mapped[str] = mapped_column(primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"), index=True)
    name: Mapped[str]
    veg_type: Mapped[VegType] = mapped_column(_one_of(VegType, "veg_type"))
    jain_friendly: Mapped[bool]
    spice_level: Mapped[int]
    allergens: Mapped[list[str]] = mapped_column(
        comment="Empty means none of the tracked allergens, not safe for everyone."
    )
    price: Mapped[int] = mapped_column(comment="Whole rupees")
    prep_minutes: Mapped[int]
    rating: Mapped[float]


# --- Accounts: deleting a user deletes everything they own


def _owner(**options: Any) -> Mapped[UUID]:
    return mapped_column(ForeignKey("users.id", ondelete="CASCADE"), **options)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("email = lower(email)", "email_lowercase"),
        CheckConstraint(
            "is_eval or (email is not null and password_hash is not null)", "can_log_in"
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    email: Mapped[str | None] = mapped_column(unique=True)
    password_hash: Mapped[str | None]
    is_eval: Mapped[bool] = mapped_column(server_default=text("false"))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Profile(Base):
    __tablename__ = "profiles"
    __table_args__ = (CheckConstraint("default_budget > 0", "default_budget"),)

    user_id: Mapped[UUID] = _owner(primary_key=True)
    address: Mapped[str | None]
    city: Mapped[City] = mapped_column(ForeignKey("cities.name"))
    lat: Mapped[float]
    lng: Mapped[float]
    diet: Mapped[Diet] = mapped_column(_one_of(Diet, "diet"))
    allergens: Mapped[list[str]] = mapped_column(
        comment="May include allergens the dataset does not track."
    )
    default_budget: Mapped[int | None]


class AccessToken(Base):
    __tablename__ = "access_tokens"

    token_hash: Mapped[str] = mapped_column(
        primary_key=True, comment="The raw token is never stored."
    )
    user_id: Mapped[UUID] = _owner(index=True)
    kind: Mapped[TokenKind] = mapped_column(_one_of(TokenKind, "kind"))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    expires_at: Mapped[datetime]
    revoked_at: Mapped[datetime | None]


# --- Ordering


class Cart(Base):
    __tablename__ = "carts"

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    user_id: Mapped[UUID] = _owner(unique=True)
    restaurant_id: Mapped[str | None] = mapped_column(ForeignKey("restaurants.id"))
    version: Mapped[int] = mapped_column(
        server_default=text("0"), comment="Rises on every change and is never reset."
    )
    constraints: Mapped[dict[str, Any]] = mapped_column(server_default=text("'{}'::jsonb"))
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now())


class CartItem(Base):
    __tablename__ = "cart_items"
    __table_args__ = (CheckConstraint(f"quantity between 1 and {MAX_DISH_QUANTITY}", "quantity"),)

    cart_id: Mapped[UUID] = mapped_column(
        ForeignKey("carts.id", ondelete="CASCADE"), primary_key=True
    )
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"), primary_key=True)
    quantity: Mapped[int]
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), comment='Finds the last item changed, for "make it two".'
    )


class GroupOrder(Base):
    """A shared link to the host's cart. Each host has at most one that has not ended."""

    __tablename__ = "group_orders"
    __table_args__ = (
        Index(
            "ix_group_orders_open_host_id",
            "host_id",
            unique=True,
            postgresql_where=text("ended_at is null"),
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    host_id: Mapped[UUID] = _owner()
    token: Mapped[str] = mapped_column(
        unique=True,
        comment="Kept readable so the host can copy the link again. It expires, and it cannot "
        "order.",
    )
    host_name: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    expires_at: Mapped[datetime]
    ended_at: Mapped[datetime | None]
    ordered: Mapped[bool] = mapped_column(server_default=text("false"))


class GroupMember(Base):
    """A guest, who has no account. Their diet and allergens apply to the whole order."""

    __tablename__ = "group_members"
    __table_args__ = (UniqueConstraint("group_id", "key_hash"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    group_id: Mapped[UUID] = mapped_column(ForeignKey("group_orders.id", ondelete="CASCADE"))
    key_hash: Mapped[str]
    name: Mapped[str]
    diet: Mapped[Diet] = mapped_column(_one_of(Diet, "diet"))
    allergens: Mapped[list[str]]
    joined_at: Mapped[datetime] = mapped_column(server_default=func.now())


class GroupItem(Base):
    """Who added what. It goes when the dish leaves the cart."""

    __tablename__ = "group_items"
    __table_args__ = (
        ForeignKeyConstraint(
            ["cart_id", "dish_id"],
            ["cart_items.cart_id", "cart_items.dish_id"],
            ondelete="CASCADE",
        ),
        CheckConstraint(f"quantity between 1 and {MAX_DISH_QUANTITY}", "quantity"),
    )

    cart_id: Mapped[UUID] = mapped_column(primary_key=True)
    dish_id: Mapped[str] = mapped_column(primary_key=True)
    member_id: Mapped[UUID] = mapped_column(
        ForeignKey("group_members.id", ondelete="CASCADE"), primary_key=True
    )
    quantity: Mapped[int]


class Confirmation(Base):
    __tablename__ = "confirmations"
    __table_args__ = (
        CheckConstraint("total > 0", "total"),
        CheckConstraint("stage in (1, 2)", "stage"),
    )

    id: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = _owner(index=True)
    cart_hash: Mapped[str]
    total: Mapped[int]
    stage: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    expires_at: Mapped[datetime]
    consumed_at: Mapped[datetime | None]
    superseded_at: Mapped[datetime | None]


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        CheckConstraint("total > 0", "total"),
        CheckConstraint("prep_minutes > 0", "prep_minutes"),
        CheckConstraint("travel_minutes >= 0", "travel_minutes"),
        Index(
            "ix_orders_next_transition_at",
            "next_transition_at",
            postgresql_where=text("next_transition_at is not null"),
        ),
        Index("ix_orders_user_id_placed_at", "user_id", "placed_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    user_id: Mapped[UUID] = _owner()
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"))
    confirmation_id: Mapped[str] = mapped_column(ForeignKey("confirmations.id"), unique=True)
    status: Mapped[OrderStatus] = mapped_column(_one_of(OrderStatus, "status"))
    total: Mapped[int]
    address: Mapped[str]
    lat: Mapped[float]
    lng: Mapped[float]
    # Fixed when the order is placed, so a menu change does not move an active order.
    prep_minutes: Mapped[int]
    travel_minutes: Mapped[int]
    placed_at: Mapped[datetime] = mapped_column(server_default=func.now())
    next_transition_at: Mapped[datetime | None]


class OrderItem(Base):
    """A copy of what was ordered, so later menu changes do not alter history."""

    __tablename__ = "order_items"
    __table_args__ = (
        CheckConstraint("quantity > 0", "quantity"),
        CheckConstraint("unit_price > 0", "unit_price"),
    )

    order_id: Mapped[UUID] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), primary_key=True
    )
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"), primary_key=True)
    name: Mapped[str]
    unit_price: Mapped[int]
    quantity: Mapped[int]


class OrderEvent(Base):
    __tablename__ = "order_events"
    # An order reaches each status once, so a repeated step fails instead of being recorded.
    __table_args__ = (UniqueConstraint("order_id", "status"),)

    id: Mapped[int] = mapped_column(Identity(always=True), primary_key=True)
    order_id: Mapped[UUID] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"))
    status: Mapped[OrderStatus] = mapped_column(_one_of(OrderStatus, "status"))
    at: Mapped[datetime] = mapped_column(server_default=func.now())


# --- Chat


class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    user_id: Mapped[UUID] = _owner(index=True)
    pending_confirmation_id: Mapped[str | None] = mapped_column(
        ForeignKey("confirmations.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(Identity(always=True), primary_key=True)
    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[MessageRole] = mapped_column(_one_of(MessageRole, "role"))
    content: Mapped[str]
    tool_trace: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB(none_as_null=True))
    # Model, token counts and cost for an assistant reply.
    usage: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
