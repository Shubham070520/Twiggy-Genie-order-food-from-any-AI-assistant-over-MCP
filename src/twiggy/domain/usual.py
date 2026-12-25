"""The dishes a user orders most, for "my usual", judged again by today's rules.

There is no separate memory. The answer comes from past orders, so it is always up to date, and
every dish is checked against the current profile, city and opening status before it is offered.
"""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine

from twiggy.db import reading
from twiggy.db.models import Dish, Order, OrderItem, Restaurant
from twiggy.domain import errors, eta
from twiggy.domain.errors import Problem
from twiggy.domain.guardrails import conflict
from twiggy.domain.records import load_dishes, load_restaurants
from twiggy.domain.shopper import load_shopper
from twiggy.domain.types import OrderStatus

RECENT_ORDERS = 20  # Older orders no longer say much about what someone likes.
MOST_DISHES = 5


class UsualDish(BaseModel):
    dish_id: str
    name: str
    restaurant_id: str
    restaurant_name: str
    price: int = Field(description="Today's price.")
    spice_level: int
    allergens: list[str]
    eta_minutes: int | None
    times_ordered: int
    last_ordered_at: datetime
    problem: Problem | None = Field(
        description="Set if this dish must not or cannot be ordered now. Explain why."
    )


class UsualDishes(BaseModel):
    dishes: list[UsualDish] = Field(
        description="The most often ordered comes first. Empty if there are no past orders."
    )


async def usual_dishes(engine: AsyncEngine, user_id: UUID, *, speed_kmph: float) -> UsualDishes:
    recent = (
        select(Order.id, Order.placed_at)
        .where(Order.user_id == user_id, Order.status != OrderStatus.CANCELLED)
        .order_by(Order.placed_at.desc())
        .limit(RECENT_ORDERS)
        .subquery()
    )
    times = func.count().label("times")
    last = func.max(recent.c.placed_at).label("last")
    async with reading(engine) as connection:
        shopper = await load_shopper(connection, user_id)
        rows = (
            await connection.execute(
                select(OrderItem.dish_id, times, last)
                .join(recent, recent.c.id == OrderItem.order_id)
                .group_by(OrderItem.dish_id)
                .order_by(times.desc(), last.desc(), OrderItem.dish_id)
                .limit(MOST_DISHES)
            )
        ).all()
        if not rows:
            return UsualDishes(dishes=[])
        found = await load_dishes(connection, Dish.id.in_([row.dish_id for row in rows]))
        places = await load_restaurants(
            connection, Restaurant.id.in_({dish.restaurant_id for dish in found})
        )
    dishes = {dish.id: dish for dish in found}
    restaurants = {place.id: place for place in places}

    usual = []
    for row in rows:
        dish = dishes[row.dish_id]
        place = restaurants[dish.restaurant_id]
        nearby = place.city == shopper.city
        # Safety first: "contains peanut" matters more than "closed".
        problem = conflict(dish, shopper.constraints)
        if problem is None and not nearby:
            problem = errors.out_of_area(place.name, place.city, shopper.city)
        if problem is None and not place.is_open:
            problem = errors.restaurant_closed(place.name)
        minutes = None
        if nearby:
            minutes = dish.prep_minutes + eta.travel_minutes(
                shopper.location, place.location, speed_kmph
            )
        usual.append(
            UsualDish(
                dish_id=dish.id,
                name=dish.name,
                restaurant_id=place.id,
                restaurant_name=place.name,
                price=dish.price,
                spice_level=dish.spice_level,
                allergens=list(dish.allergens),
                eta_minutes=minutes,
                times_ordered=row.times,
                last_ordered_at=row.last,
                problem=problem,
            )
        )
    return UsualDishes(dishes=usual)
