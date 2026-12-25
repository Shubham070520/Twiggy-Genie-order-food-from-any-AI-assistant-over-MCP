"""The cart. One per user, holding dishes from one restaurant.

Each change runs in its own transaction and locks the cart row first, so simultaneous changes
happen one after the other.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from twiggy.db import reading
from twiggy.db.models import Cart, CartItem, Dish
from twiggy.domain import errors, eta
from twiggy.domain.errors import DomainError, Problem
from twiggy.domain.guardrails import (
    StatedConstraints,
    conflict,
    untracked_allergen_warnings,
)
from twiggy.domain.records import (
    DISH_COLUMNS,
    DishRecord,
    RestaurantRecord,
    clean_id,
    dish_record,
    load_dishes,
    load_restaurant,
)
from twiggy.domain.shopper import Shopper, load_shopper
from twiggy.domain.types import MAX_DISH_QUANTITY, Diet

# --- Outputs


class CartItemView(BaseModel):
    dish_id: str
    name: str
    unit_price: int
    quantity: int
    line_total: int
    spice_level: int
    allergens: list[str] = Field(description="Tracked allergens this dish contains.")
    conflict: Problem | None = Field(description="Set if this dish must be removed to order.")


class CartRestaurantView(BaseModel):
    id: str
    name: str
    is_open: bool


class CartConstraintsView(BaseModel):
    diet: Diet
    allergens: list[str]
    max_total: int | None
    max_eta_minutes: int | None
    budget: int | None


class CartView(BaseModel):
    restaurant: CartRestaurantView | None
    items: list[CartItemView] = Field(description="The last item changed comes last.")
    total: int
    eta_minutes: int | None
    constraints: CartConstraintsView
    problems: list[Problem] = Field(description="Reasons this cart cannot be ordered yet.")
    warnings: list[str]


# --- State and rules


@dataclass(frozen=True)
class CartLine:
    dish: DishRecord
    quantity: int


@dataclass(frozen=True)
class CartState:
    """Everything the rules need to judge a cart."""

    version: int
    shopper: Shopper
    restaurant: RestaurantRecord | None
    lines: Sequence[CartLine]

    @property
    def total(self) -> int:
        return sum(line.dish.price * line.quantity for line in self.lines)

    def quantity_of(self, dish_id: str) -> int:
        return next((line.quantity for line in self.lines if line.dish.id == dish_id), 0)

    def eta_minutes(self, speed_kmph: float) -> int | None:
        if not self.lines or not self.restaurant or self.restaurant.city != self.shopper.city:
            return None
        travel = eta.travel_minutes(self.shopper.location, self.restaurant.location, speed_kmph)
        return eta.cart_eta((line.dish.prep_minutes for line in self.lines), travel)


def _restaurant_problem(restaurant: RestaurantRecord, shopper: Shopper) -> Problem | None:
    if restaurant.city != shopper.city:
        return errors.out_of_area(restaurant.name, restaurant.city, shopper.city)
    if not restaurant.is_open:
        return errors.restaurant_closed(restaurant.name)
    return None


def cart_problems(state: CartState) -> list[Problem]:
    """Everything that must be fixed before this cart can be ordered."""
    problems = [conflict(line.dish, state.shopper.constraints) for line in state.lines]
    if state.restaurant:
        problems.insert(0, _restaurant_problem(state.restaurant, state.shopper))
    return [problem for problem in problems if problem]


def over_limits(state: CartState) -> list[str]:
    """The user's own price limits that this cart exceeds."""
    limits = state.shopper.constraints
    warnings = []
    if limits.max_total is not None and state.total > limits.max_total:
        warnings.append(
            f"The total of ₹{state.total} is over the ₹{limits.max_total} limit "
            "set in this conversation."
        )
    if limits.budget is not None and state.total > limits.budget:
        warnings.append(
            f"The total of ₹{state.total} is over the usual budget of ₹{limits.budget}."
        )
    return warnings


def cart_warnings(state: CartState, speed_kmph: float) -> list[str]:
    """Things the user should know, but may accept."""
    limits = state.shopper.constraints
    minutes = state.eta_minutes(speed_kmph)
    warnings = over_limits(state)
    if guests := len(state.shopper.guests):
        # Not their names: guests choose those, and assistants read this.
        warnings.append(
            f"This is a group order. The diet and allergies of {guests} "
            f"guest{'s' if guests > 1 else ''} also apply to every dish."
        )
    if (
        limits.max_eta_minutes is not None
        and minutes is not None
        and minutes > limits.max_eta_minutes
    ):
        warnings.append(
            f"Delivery would take about {minutes} minutes, longer than the "
            f"{limits.max_eta_minutes} minutes the user asked for."
        )
    return warnings + untracked_allergen_warnings(limits)


def cart_view(state: CartState, speed_kmph: float) -> CartView:
    limits = state.shopper.constraints
    restaurant = None
    if state.restaurant:
        restaurant = CartRestaurantView(
            id=state.restaurant.id, name=state.restaurant.name, is_open=state.restaurant.is_open
        )
    return CartView(
        restaurant=restaurant,
        items=[
            CartItemView(
                dish_id=line.dish.id,
                name=line.dish.name,
                unit_price=line.dish.price,
                quantity=line.quantity,
                line_total=line.dish.price * line.quantity,
                spice_level=line.dish.spice_level,
                allergens=list(line.dish.allergens),
                conflict=conflict(line.dish, limits),
            )
            for line in state.lines
        ],
        total=state.total,
        eta_minutes=state.eta_minutes(speed_kmph),
        constraints=CartConstraintsView(
            diet=limits.diet,
            allergens=list(limits.allergens),
            max_total=limits.max_total,
            max_eta_minutes=limits.max_eta_minutes,
            budget=limits.budget,
        ),
        problems=cart_problems(state),
        warnings=cart_warnings(state, speed_kmph),
    )


# --- Reading and writing


async def load_cart(connection: AsyncConnection, user_id: UUID) -> CartState:
    shopper = await load_shopper(connection, user_id)
    cart = (
        await connection.execute(
            select(Cart.id, Cart.version, Cart.restaurant_id).where(Cart.user_id == user_id)
        )
    ).one_or_none()
    if cart is None:
        return CartState(0, shopper, None, [])
    rows = await connection.execute(
        select(*DISH_COLUMNS, CartItem.quantity)
        .join(CartItem, CartItem.dish_id == Dish.id)
        .where(CartItem.cart_id == cart.id)
        .order_by(CartItem.updated_at, Dish.id)
    )
    restaurant = None
    if cart.restaurant_id:
        restaurant = await load_restaurant(connection, cart.restaurant_id)
    return CartState(
        cart.version,
        shopper,
        restaurant,
        [CartLine(dish_record(row), row.quantity) for row in rows],
    )


async def lock_cart(connection: AsyncConnection, user_id: UUID) -> UUID:
    """Creates the cart if needed, then holds it until the transaction ends."""
    await connection.execute(
        insert(Cart).values(user_id=user_id).on_conflict_do_nothing(index_elements=[Cart.user_id])
    )
    found = await connection.execute(
        select(Cart.id).where(Cart.user_id == user_id).with_for_update()
    )
    return found.scalar_one()


async def _save(
    connection: AsyncConnection,
    cart_id: UUID,
    restaurant_id: str | None,
    stated: StatedConstraints,
) -> None:
    await connection.execute(
        update(Cart)
        .where(Cart.id == cart_id)
        .values(
            restaurant_id=restaurant_id,
            constraints=stated.model_dump(mode="json", exclude_defaults=True),
            version=Cart.version + 1,
            updated_at=func.clock_timestamp(),
        )
    )


async def _set_quantity(
    connection: AsyncConnection, cart_id: UUID, dish_id: str, quantity: int
) -> None:
    values = {"quantity": quantity, "updated_at": func.clock_timestamp()}
    await connection.execute(
        insert(CartItem)
        .values(cart_id=cart_id, dish_id=dish_id, **values)
        .on_conflict_do_update(index_elements=[CartItem.cart_id, CartItem.dish_id], set_=values)
    )


async def empty_cart(connection: AsyncConnection, cart_id: UUID, stated: StatedConstraints) -> None:
    """Stated allergens and diet stay; price and time limits go."""
    await connection.execute(delete(CartItem).where(CartItem.cart_id == cart_id))
    await _save(connection, cart_id, None, stated.safety_only())


def check_quantity(quantity: int, lowest: int) -> None:
    # Checked at run time too, because True counts as an int.
    if type(quantity) is not int or not lowest <= quantity <= MAX_DISH_QUANTITY:
        raise DomainError(
            errors.invalid_quantity(
                f"Quantity must be a whole number from {lowest} to {MAX_DISH_QUANTITY}."
            )
        )


async def view_cart(engine: AsyncEngine, user_id: UUID, *, speed_kmph: float) -> CartView:
    async with reading(engine) as connection:
        return cart_view(await load_cart(connection, user_id), speed_kmph)


async def _check_addition(
    connection: AsyncConnection,
    state: CartState,
    dish_id: str,
    quantity: int,
    stated: StatedConstraints,
    replace_cart: bool,
) -> RestaurantRecord | Problem:
    """The restaurant to order from, or why the dish cannot be added."""
    dishes = await load_dishes(connection, Dish.id == dish_id)
    if not dishes:
        return errors.dish_not_found()
    dish = dishes[0]
    restaurant = await load_restaurant(connection, dish.restaurant_id)
    if restaurant is None:
        return errors.dish_not_found()

    limits = state.shopper.constraints_with(stated)
    problem = _restaurant_problem(restaurant, state.shopper) or conflict(dish, limits)
    if problem:
        return problem
    if state.restaurant and state.restaurant.id != restaurant.id and not replace_cart:
        return errors.restaurant_mismatch(state.restaurant.name)
    already = state.quantity_of(dish_id)
    if already + quantity > MAX_DISH_QUANTITY:
        return errors.invalid_quantity(
            f"The cart already has {already} of this dish, and the limit is {MAX_DISH_QUANTITY}."
        )
    return restaurant


async def add_dish(
    connection: AsyncConnection,
    cart_id: UUID,
    state: CartState,
    dish_id: str,
    quantity: int,
    new: StatedConstraints | None = None,
    *,
    replace_cart: bool = False,
) -> Problem | None:
    """Adds to a cart the caller has locked, or says why not."""
    new = new or StatedConstraints()
    stated = state.shopper.stated
    current_id = state.restaurant.id if state.restaurant else None
    result = await _check_addition(
        connection, state, dish_id, quantity, stated.tightened_by(new), replace_cart
    )
    if isinstance(result, Problem):
        # Remember a new allergy or diet even so. Otherwise "I'm allergic to peanuts, add the
        # chikki" would be refused, and the next add could still bring peanuts.
        safer = stated.tightened_by(new.safety_only())
        if safer != stated:
            await _save(connection, cart_id, current_id, safer)
        return result
    if current_id not in (None, result.id):
        await connection.execute(delete(CartItem).where(CartItem.cart_id == cart_id))
        stated = stated.safety_only()
    await _set_quantity(connection, cart_id, dish_id, state.quantity_of(dish_id) + quantity)
    await _save(connection, cart_id, result.id, stated.tightened_by(new))
    return None


async def add_to_cart(
    engine: AsyncEngine,
    user_id: UUID,
    dish_id: str,
    quantity: int = 1,
    constraints: StatedConstraints | None = None,
    *,
    replace_cart: bool = False,
    speed_kmph: float,
) -> CartView:
    """Adds to any quantity already there.

    ``replace_cart`` matters only when the cart holds dishes from another restaurant.
    """
    check_quantity(quantity, lowest=1)
    dish_id = clean_id(dish_id)
    async with engine.begin() as connection:
        cart_id = await lock_cart(connection, user_id)
        state = await load_cart(connection, user_id)
        problem = await add_dish(
            connection, cart_id, state, dish_id, quantity, constraints, replace_cart=replace_cart
        )
        if problem is None:
            state = await load_cart(connection, user_id)
    # Raised after the transaction, so that any constraints saved with the refusal are kept.
    if problem:
        raise DomainError(problem)
    return cart_view(state, speed_kmph)


async def set_dish(
    connection: AsyncConnection, cart_id: UUID, state: CartState, dish_id: str, quantity: int
) -> None:
    """Sets an exact quantity in a cart the caller has locked."""
    line = next((line for line in state.lines if line.dish.id == dish_id), None)
    if line is None or state.restaurant is None:
        raise DomainError(errors.not_in_cart())
    if quantity == line.quantity:
        return
    restaurant_id: str | None = state.restaurant.id
    if quantity == 0:
        await connection.execute(
            delete(CartItem).where(CartItem.cart_id == cart_id, CartItem.dish_id == dish_id)
        )
        if len(state.lines) == 1:
            restaurant_id = None
    else:
        problem = _restaurant_problem(state.restaurant, state.shopper) or conflict(
            line.dish, state.shopper.constraints
        )
        if problem and quantity > line.quantity:
            raise DomainError(problem)
        await _set_quantity(connection, cart_id, dish_id, quantity)
    await _save(connection, cart_id, restaurant_id, state.shopper.stated)


async def update_cart_item(
    engine: AsyncEngine, user_id: UUID, dish_id: str, quantity: int, *, speed_kmph: float
) -> CartView:
    """Sets an exact quantity; 0 removes the dish, which always works."""
    check_quantity(quantity, lowest=0)
    dish_id = clean_id(dish_id)
    async with engine.begin() as connection:
        cart_id = await lock_cart(connection, user_id)
        state = await load_cart(connection, user_id)
        await set_dish(connection, cart_id, state, dish_id, quantity)
        return cart_view(await load_cart(connection, user_id), speed_kmph)


async def forget_stated_constraints(engine: AsyncEngine, user_id: UUID) -> None:
    """For a new conversation: limits said in the old one no longer apply. The items stay."""
    async with engine.begin() as connection:
        cart_id = await lock_cart(connection, user_id)
        state = await load_cart(connection, user_id)
        if state.shopper.stated != StatedConstraints():
            restaurant_id = state.restaurant.id if state.restaurant else None
            await _save(connection, cart_id, restaurant_id, StatedConstraints())


async def state_limit(engine: AsyncEngine, user_id: UUID, max_total: int) -> None:
    """Saves a price limit the user stated in chat. Like any stated limit, it can only tighten."""
    async with engine.begin() as connection:
        cart_id = await lock_cart(connection, user_id)
        state = await load_cart(connection, user_id)
        stated = state.shopper.stated.tightened_by(StatedConstraints(max_total=max_total))
        if stated != state.shopper.stated:
            restaurant_id = state.restaurant.id if state.restaurant else None
            await _save(connection, cart_id, restaurant_id, stated)


async def clear_cart(engine: AsyncEngine, user_id: UUID, *, speed_kmph: float) -> CartView:
    async with engine.begin() as connection:
        cart_id = await lock_cart(connection, user_id)
        state = await load_cart(connection, user_id)
        if state.lines:
            await empty_cart(connection, cart_id, state.shopper.stated)
            state = await load_cart(connection, user_id)
        return cart_view(state, speed_kmph)
