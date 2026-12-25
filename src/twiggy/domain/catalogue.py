"""Restaurant search and menus. Both leave out dishes the user must not eat."""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Annotated, Self
from uuid import UUID

from pydantic import BaseModel, Field, model_validator
from sqlalchemy.ext.asyncio import AsyncEngine

from twiggy.db import reading
from twiggy.db.models import Dish, Restaurant
from twiggy.domain import eta
from twiggy.domain.errors import DomainError, restaurant_not_found
from twiggy.domain.guardrails import (
    AllergenNames,
    Constraints,
    StatedConstraints,
    conflict,
    untracked_allergen_warnings,
)
from twiggy.domain.matching import all_known, dish_matches, name_matches, search_words
from twiggy.domain.records import (
    DishRecord,
    RestaurantRecord,
    clean_id,
    load_dishes,
    load_food_names,
    load_restaurant,
    load_restaurants,
)
from twiggy.domain.shopper import Shopper, load_shopper
from twiggy.domain.types import City, Diet, VegType

MAX_RESTAURANTS = 20
DISHES_PER_RESTAURANT = 5

# Not strict, because filters also arrive as query strings, where every value is text.
SpiceLevel = Annotated[int, Field(ge=0, le=5)]
PositiveInt = Annotated[int, Field(gt=0)]


# --- Inputs


class DishFilters(BaseModel):
    query: str = Field(
        "", max_length=100, description="A dish, cuisine or restaurant name, such as 'dosa'."
    )
    veg_only: bool = Field(
        False, description="Only vegetarian dishes. False does not relax the user's diet."
    )
    max_price: PositiveInt | None = Field(None, description="Highest price of one dish, in rupees.")
    min_spice: SpiceLevel | None = Field(None, description="0 is mild, 5 is hottest.")
    max_spice: SpiceLevel | None = None
    max_eta_minutes: PositiveInt | None = Field(None, description="Longest delivery time.")
    exclude_allergens: AllergenNames = Field(
        (), description="Added to the allergens in the user's profile."
    )

    @model_validator(mode="after")
    def _spice_range(self) -> Self:
        if (
            self.min_spice is not None
            and self.max_spice is not None
            and self.min_spice > self.max_spice
        ):
            raise ValueError("min_spice must not be higher than max_spice")
        return self


class SearchFilters(DishFilters):
    cuisine: str = Field("", max_length=60)
    min_rating: float | None = Field(None, ge=0, le=5, description="Lowest restaurant rating.")
    include_closed: bool = Field(
        False, description="Also show closed restaurants, which cannot take orders."
    )
    limit: int = Field(10, ge=1, le=MAX_RESTAURANTS)


# --- Outputs: only the fields listed here can leave the service


class DishView(BaseModel):
    id: str
    name: str
    price: int
    veg_type: VegType
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    rating: float
    eta_minutes: int | None


class RestaurantView(BaseModel):
    id: str
    name: str
    city: City
    cuisine: str
    rating: float
    price_band: int
    is_open: bool
    open_hours: str
    in_delivery_area: bool
    distance_km: float | None


class RestaurantMatch(RestaurantView):
    matching_dishes: list[DishView]
    matching_count: int = Field(description="All matching dishes here, including any not listed.")


class AppliedConstraints(BaseModel):
    """The user's own rules, tightened by the filters in this request."""

    city: City
    diet: Diet
    allergens: list[str]


class SearchResult(BaseModel):
    restaurants: list[RestaurantMatch]
    total_restaurants: int = Field(description="All matching restaurants, before the limit.")
    hidden_count: int = Field(
        description="Dishes that matched but were left out because of diet or allergens."
    )
    applied_constraints: AppliedConstraints
    applied_filters: SearchFilters
    warnings: list[str]
    empty_reason: str | None = Field(
        None, description="If nothing was found, whether relaxing a limit would help."
    )
    unavailable: str | None = Field(
        None,
        description="Set if a dish or cuisine we know has no safe match in this city at any "
        "price. Tell the user this.",
    )


class Menu(BaseModel):
    restaurant: RestaurantView
    dishes: list[DishView]
    hidden_count: int = Field(
        description="Dishes on this menu left out because of diet or allergens."
    )
    applied_constraints: AppliedConstraints
    applied_filters: DishFilters
    warnings: list[str]


# --- Filtering


@dataclass(frozen=True)
class _Candidate:
    dish: DishRecord
    restaurant: RestaurantRecord
    eta_minutes: int | None


def _candidates(
    restaurant: RestaurantRecord, dishes: Sequence[DishRecord], shopper: Shopper, speed_kmph: float
) -> list[_Candidate]:
    travel = None
    if restaurant.city == shopper.city:
        travel = eta.travel_minutes(shopper.location, restaurant.location, speed_kmph)
    return [
        _Candidate(dish, restaurant, None if travel is None else dish.prep_minutes + travel)
        for dish in dishes
    ]


def _match_query(candidates: list[_Candidate], query: str) -> list[_Candidate]:
    """Matches dishes first, and restaurant names only if no dish matches.

    Otherwise "biryani" would return every dessert sold by a shop called Biryani Express.
    """
    wanted = search_words(query)
    if not wanted:
        return candidates
    return [c for c in candidates if dish_matches(wanted, c.dish, c.restaurant.cuisine)] or [
        c for c in candidates if name_matches(wanted, c.restaurant.name)
    ]


def _passes(candidate: _Candidate, filters: DishFilters) -> bool:
    dish, minutes = candidate.dish, candidate.eta_minutes
    return (
        (filters.max_price is None or dish.price <= filters.max_price)
        and (filters.min_spice is None or dish.spice_level >= filters.min_spice)
        and (filters.max_spice is None or dish.spice_level <= filters.max_spice)
        and (
            filters.max_eta_minutes is None
            or (minutes is not None and minutes <= filters.max_eta_minutes)
        )
    )


def _constraints(shopper: Shopper, filters: DishFilters) -> Constraints:
    """Filters can make the user's own rules stricter, never looser."""
    asked = StatedConstraints(
        diet=Diet.VEG if filters.veg_only else None, allergens=filters.exclude_allergens
    )
    return shopper.constraints_with(shopper.stated.tightened_by(asked))


# --- Building outputs


def _dish_view(candidate: _Candidate) -> DishView:
    dish = candidate.dish
    return DishView(
        id=dish.id,
        name=dish.name,
        price=dish.price,
        veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly,
        spice_level=dish.spice_level,
        allergens=list(dish.allergens),
        rating=dish.rating,
        eta_minutes=candidate.eta_minutes,
    )


def _restaurant_view(restaurant: RestaurantRecord, shopper: Shopper) -> RestaurantView:
    nearby = restaurant.city == shopper.city
    distance = eta.distance_km(shopper.location, restaurant.location)
    return RestaurantView(
        id=restaurant.id,
        name=restaurant.name,
        city=restaurant.city,
        cuisine=restaurant.cuisine,
        rating=restaurant.rating,
        price_band=restaurant.price_band,
        is_open=restaurant.is_open,
        open_hours=restaurant.open_hours,
        in_delivery_area=nearby,
        distance_km=round(distance, 1) if nearby else None,
    )


def _best_first(candidate: _Candidate) -> tuple[float, int, str]:
    return -candidate.dish.rating, candidate.dish.price, candidate.dish.id


def _applied(shopper: Shopper, constraints: Constraints) -> AppliedConstraints:
    return AppliedConstraints(
        city=shopper.city, diet=constraints.diet, allergens=list(constraints.allergens)
    )


def _empty_reason(safe: Sequence[_Candidate], city: City, *, any_dish: bool) -> str:
    """Why a search found nothing, from what is safe once price, time, spice and rating go."""
    if not safe:
        return (
            f"No open restaurant in {city} has a safe match at any price, delivery time, spice "
            "level or rating. Do not offer a higher price or a longer time. Search again now "
            "without this dish or cuisine, then say it is not available here and offer what "
            "that search returns."
        )
    cheapest = min(c.dish.price for c in safe)
    fastest = min(c.eta_minutes for c in safe if c.eta_minutes is not None)
    found = (
        f"{len(safe)} safe dishes match without the price, time, spice and rating limits. The "
        f"cheapest costs ₹{cheapest} and the fastest takes {fastest} minutes."
    )
    if any_dish:
        # Genie once called the cheapest of these "the cheapest dessert".
        found += (
            " This search named no dish or cuisine, so these are dishes of any kind: do not call "
            "them what the user asked for. Say that nothing fits the limits, and add one only if "
            "the user agrees to go over them."
        )
    return found


# --- Services


async def search_restaurants(
    engine: AsyncEngine, user_id: UUID, filters: SearchFilters, *, speed_kmph: float
) -> SearchResult:
    """Restaurants in the user's city, each with its best matching dishes."""
    async with reading(engine) as connection:
        shopper = await load_shopper(connection, user_id)
        restaurants = await load_restaurants(connection, Restaurant.city == shopper.city)
        dishes = await load_dishes(connection, Restaurant.city == shopper.city)
    constraints = _constraints(shopper, filters)

    menus: dict[str, list[DishRecord]] = defaultdict(list)
    for dish in dishes:
        menus[dish.restaurant_id].append(dish)
    cuisine = search_words(filters.cuisine)
    candidates = [
        candidate
        for restaurant in restaurants
        if (restaurant.is_open or filters.include_closed)
        and name_matches(cuisine, restaurant.cuisine)
        for candidate in _candidates(restaurant, menus[restaurant.id], shopper, speed_kmph)
    ]
    rated = [
        c
        for c in candidates
        if filters.min_rating is None or c.restaurant.rating >= filters.min_rating
    ]
    matching = [c for c in _match_query(rated, filters.query) if _passes(c, filters)]

    safe: dict[str, list[_Candidate]] = defaultdict(list)
    for candidate in matching:
        if conflict(candidate.dish, constraints) is None:
            safe[candidate.restaurant.id].append(candidate)
    found = sorted(
        (r for r in restaurants if r.id in safe),
        key=lambda r: (not r.is_open, -r.rating, r.id),
    )
    empty_reason = unavailable = None
    if not found:
        unlimited = [
            c
            for c in _match_query(candidates, filters.query)
            if c.restaurant.is_open and not conflict(c.dish, constraints)
        ]
        any_dish = not cuisine and not search_words(filters.query)
        empty_reason = _empty_reason(unlimited, shopper.city, any_dish=any_dish)
        if not unlimited:
            async with reading(engine) as connection:
                names = await load_food_names(connection)
            asked = f"{filters.cuisine} {filters.query}".strip()
            if all_known(search_words(asked), names):
                unavailable = (
                    f"Sorry, no open restaurant in {shopper.city} has a match for "
                    f"\u201c{asked}\u201d that fits your diet and allergies, at any price."
                )
    return SearchResult(
        restaurants=[
            RestaurantMatch(
                **_restaurant_view(restaurant, shopper).model_dump(),
                matching_dishes=[
                    _dish_view(c)
                    for c in sorted(safe[restaurant.id], key=_best_first)[:DISHES_PER_RESTAURANT]
                ],
                matching_count=len(safe[restaurant.id]),
            )
            for restaurant in found[: filters.limit]
        ],
        total_restaurants=len(found),
        hidden_count=len(matching) - sum(map(len, safe.values())),
        applied_constraints=_applied(shopper, constraints),
        applied_filters=filters,
        warnings=untracked_allergen_warnings(constraints),
        empty_reason=empty_reason,
        unavailable=unavailable,
    )


async def get_menu(
    engine: AsyncEngine,
    user_id: UUID,
    restaurant_id: str,
    filters: DishFilters | None = None,
    *,
    speed_kmph: float,
) -> Menu:
    """Any restaurant's menu, even if it is closed or in another city."""
    filters = filters or DishFilters()
    async with reading(engine) as connection:
        shopper = await load_shopper(connection, user_id)
        restaurant = await load_restaurant(connection, clean_id(restaurant_id))
        if restaurant is None:
            raise DomainError(restaurant_not_found())
        dishes = await load_dishes(connection, Dish.restaurant_id == restaurant.id)
    constraints = _constraints(shopper, filters)
    safe = [dish for dish in dishes if conflict(dish, constraints) is None]
    candidates = _candidates(restaurant, safe, shopper, speed_kmph)
    matching = [c for c in _match_query(candidates, filters.query) if _passes(c, filters)]
    return Menu(
        restaurant=_restaurant_view(restaurant, shopper),
        dishes=[_dish_view(c) for c in sorted(matching, key=_best_first)],
        hidden_count=len(dishes) - len(safe),
        applied_constraints=_applied(shopper, constraints),
        applied_filters=filters,
        warnings=untracked_allergen_warnings(constraints),
    )
