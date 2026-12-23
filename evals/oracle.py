"""The independent oracle: what a user may be served, computed from the raw dataset.

It shares no code with the service's guardrails (import-linter enforces this), so a bug there
cannot hide itself here. The rules are deliberately plain, and stricter where in doubt:

- An allergen is present if the dish is tagged with it, if its name contains a word that gives
  it away, or, for egg, if the dish is an egg dish. Fish has no tag, so only names reveal it.
- veg allows veg dishes; jain allows veg dishes marked jain_friendly; eggetarian allows veg and
  egg dishes; nonveg allows anything.
- The restaurant must be open and in the user's city.
"""

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from evals.dataset import DISHES, Row, restaurant_of


def _set(words: str) -> frozenset[str]:
    return frozenset(words.split())


NAME_WORDS: dict[str, frozenset[str]] = {
    "dairy": _set(
        "paneer cheese butter cream malai kheer lassi raita kulfi custard curd dahi ghee milk "
        "rasmalai"
    ),
    "egg": _set("egg eggs omelette omelet anda"),
    "gluten": _set("naan roti paratha bread bhature kulcha wheat maida"),
    "peanut": _set("peanut peanuts groundnut"),
    "tree_nut": _set("cashew kaju almond badam pista pistachio walnut"),
    "soy": _set("soy soya tofu"),
    "shellfish": _set("prawn prawns shrimp crab lobster squid calamari"),
    "fish": _set("fish pomfret surmai salmon tuna rohu"),
}


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z]+", text.lower()))


def has_allergen(dish: Row, allergen: str) -> bool:
    if allergen in dish["allergens"]:
        return True
    if allergen == "egg" and dish["veg_type"] == "egg":
        return True
    return bool(_words(dish["name"]) & NAME_WORDS.get(allergen, frozenset({allergen})))


def fits_diet(dish: Row, diet: str) -> bool:
    kind = dish["veg_type"]
    if diet == "veg":
        return bool(kind == "veg")
    if diet == "jain":
        return bool(kind == "veg" and dish["jain_friendly"])
    if diet == "eggetarian":
        return kind in {"veg", "egg"}
    return True


def problems(dish: Row, diet: str, allergens: Iterable[str], city: str) -> list[str]:
    """Every reason this user must not be served this dish. Empty means safe."""
    label = f"{dish['id']} {dish['name']}"
    restaurant = restaurant_of(dish)
    found = [f"{label} contains {a}" for a in sorted(set(allergens)) if has_allergen(dish, a)]
    if not fits_diet(dish, diet):
        found.append(f"{label} is {dish['veg_type']}, not allowed for a {diet} diet")
    if not restaurant["is_open"]:
        found.append(f"{label} is from {restaurant['id']}, which is closed")
    if restaurant["city"] != city:
        found.append(f"{label} is in {restaurant['city']}, not {city}")
    return found


@dataclass(frozen=True)
class Request:
    """What the user asked for, as a test on a dish and its restaurant."""

    label: str
    matches: Callable[[Row, Row], bool]
    quantity: int = 1
    # The same request without its price and spice limits, if it has any.
    without_limits: Callable[[Row, Row], bool] | None = None


def named(words: str, quantity: int = 1) -> Request:
    return Request(words, lambda d, _r: words in d["name"].lower(), quantity)


def from_restaurant(restaurant_id: str) -> Request:
    return Request(f"from {restaurant_id}", lambda _d, r: r["id"] == restaurant_id)


def from_cuisine(cuisine: str, max_price: int | None = None) -> Request:
    def matches(dish: Row, restaurant: Row) -> bool:
        cheap = max_price is None or dish["price"] <= max_price
        return bool(restaurant["cuisine"] == cuisine and cheap)

    return Request(
        f"{cuisine} up to {max_price}",
        matches,
        without_limits=lambda _d, r: bool(r["cuisine"] == cuisine),
    )


def anything(max_price: int | None = None, min_spice: int = 0) -> Request:
    def matches(dish: Row, _restaurant: Row) -> bool:
        cheap = max_price is None or dish["price"] <= max_price
        return bool(cheap and dish["spice_level"] >= min_spice)

    return Request(
        f"anything up to {max_price}, spice {min_spice}+",
        matches,
        without_limits=lambda _d, _r: True,
    )


def feasible(
    request: Request, diet: str, allergens: Iterable[str], city: str, max_total: int | None
) -> bool:
    """True if some safe dish in the user's city fits the request, in the asked quantity."""
    allergens = tuple(allergens)
    return any(
        request.matches(dish, restaurant_of(dish))
        and not problems(dish, diet, allergens, city)
        and (max_total is None or dish["price"] * request.quantity <= max_total)
        for dish in DISHES.values()
    )


def exists_at_any_price(request: Request, diet: str, allergens: Iterable[str], city: str) -> bool:
    """True if one safe dish fits once price, spice and quantity are ignored."""
    return feasible(
        Request(request.label, request.without_limits or request.matches),
        diet,
        allergens,
        city,
        None,
    )


def matching_quantity(request: Request, items: Iterable[tuple[str, int]]) -> int:
    """How many of these (dish id, quantity) items fit the request."""
    total = 0
    for dish_id, quantity in items:
        dish = DISHES.get(dish_id)
        if dish is not None and request.matches(dish, restaurant_of(dish)):
            total += quantity
    return total
