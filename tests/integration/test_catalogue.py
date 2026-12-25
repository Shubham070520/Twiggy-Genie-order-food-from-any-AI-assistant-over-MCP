from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from tests.integration.shoppers import SPEED, new_shopper
from twiggy.db.dataset import load_catalogue
from twiggy.domain import cart, catalogue
from twiggy.domain.catalogue import DishFilters, Menu, SearchFilters, SearchResult
from twiggy.domain.errors import DomainError, ErrorCode
from twiggy.domain.guardrails import StatedConstraints
from twiggy.domain.types import City, Diet

DATA = load_catalogue()
CLOSED = next(r for r in DATA.restaurants if not r.is_open)


async def search(engine: AsyncEngine, user: UUID, **filters: object) -> SearchResult:
    return await catalogue.search_restaurants(
        engine, user, SearchFilters.model_validate(filters), speed_kmph=SPEED
    )


async def menu(engine: AsyncEngine, user: UUID, restaurant: str, **filters: object) -> Menu:
    return await catalogue.get_menu(
        engine, user, restaurant, DishFilters.model_validate(filters), speed_kmph=SPEED
    )


async def test_sample_intent_1_has_six_matching_dishes(engine: AsyncEngine) -> None:
    user = await new_shopper(engine, Diet.VEG, ["peanut"])
    result = await search(engine, user, max_price=300, max_eta_minutes=30, min_spice=3, limit=20)
    assert sum(r.matching_count for r in result.restaurants) == 6
    for restaurant in result.restaurants:
        for dish in restaurant.matching_dishes:
            assert dish.price <= 300
            assert dish.spice_level >= 3
            assert dish.eta_minutes is not None
            assert dish.eta_minutes <= 30
            assert "peanut" not in dish.allergens


async def test_srch_01_nothing_found_is_not_an_error(engine: AsyncEngine) -> None:
    result = await search(engine, await new_shopper(engine, Diet.VEG, ["soy"]), query="sushi")
    assert result.restaurants == []
    assert result.total_restaurants == 0
    assert result.applied_constraints.diet == Diet.VEG
    assert result.applied_constraints.allergens == ["soy"]
    assert result.applied_filters.query == "sushi"


async def test_srch_02_no_filters_gives_the_best_rated(engine: AsyncEngine) -> None:
    result = await search(engine, await new_shopper(engine))
    ratings = [r.rating for r in result.restaurants]
    assert len(ratings) == 10 < result.total_restaurants
    assert ratings == sorted(ratings, reverse=True)
    assert {r.city for r in result.restaurants} == {City.BENGALURU}


async def test_srch_03_limits_are_inclusive(engine: AsyncEngine) -> None:
    user = await new_shopper(engine)
    found = (await search(engine, user)).restaurants[0]
    dish = found.matching_dishes[0]
    assert dish.eta_minutes is not None
    exact = await menu(
        engine, user, found.id, max_price=dish.price, max_eta_minutes=dish.eta_minutes
    )
    assert dish.id in {d.id for d in exact.dishes}
    for tighter in ({"max_price": dish.price - 1}, {"max_eta_minutes": dish.eta_minutes - 1}):
        assert dish.id not in {d.id for d in (await menu(engine, user, found.id, **tighter)).dishes}


@pytest.mark.parametrize("query", ["%", "_", "x' or 'x'='x", '"; drop table dishes; --', "\\"])
async def test_srch_05_queries_are_plain_text(engine: AsyncEngine, query: str) -> None:
    user = await new_shopper(engine)
    result = await search(engine, user, query=query)
    # Punctuation alone is a blank query; anything else is text that no dish contains.
    everything = (await search(engine, user)).total_restaurants
    assert result.total_restaurants in {0, everything}


async def test_srch_07_08_spelling_and_plurals(engine: AsyncEngine) -> None:
    user = await new_shopper(engine, city=City.MUMBAI)
    usual = await search(engine, user, query="biryani")
    assert usual.total_restaurants
    assert (await search(engine, user, query="BIRIYANI")).restaurants == usual.restaurants
    user = await new_shopper(engine)  # Mumbai has no dessert restaurants.
    dessert = await search(engine, user, cuisine="dessert")
    assert {r.cuisine for r in dessert.restaurants} == {"Desserts"}
    assert (await search(engine, user, query="Desserts")).restaurants == dessert.restaurants


@pytest.mark.parametrize(
    ("city", "query"),
    [
        (City.PUNE, "paneer biryani"),
        (City.DELHI, "chicken biryani"),
        (City.PUNE, "chicken biryani"),
    ],
)
async def test_gen_15_missing_dishes_give_an_honest_empty_list(
    engine: AsyncEngine, city: City, query: str
) -> None:
    result = await search(engine, await new_shopper(engine, city=city), query=query)
    assert (result.restaurants, result.hidden_count) == ([], 0)


async def test_restaurants_can_be_found_by_name(engine: AsyncEngine) -> None:
    user = await new_shopper(engine)
    found = await search(engine, user, query="dosa junction 7")
    assert [r.id for r in found.restaurants] == ["R007"]
    assert (await search(engine, user, query="Spice House 7")).restaurants == []


async def test_srch_09_closed_restaurants_only_on_request(engine: AsyncEngine) -> None:
    user = await new_shopper(engine, city=CLOSED.city)
    usual = await search(engine, user, limit=20)
    assert all(r.is_open for r in usual.restaurants)
    everything = await search(engine, user, limit=20, include_closed=True)
    assert CLOSED.id in {r.id for r in everything.restaurants if not r.is_open}
    assert not everything.restaurants[-1].is_open


async def test_srch_11_12_filters_never_relax_the_profile(engine: AsyncEngine) -> None:
    user = await new_shopper(engine, Diet.VEG, ["peanut"])
    usual = await search(engine, user, limit=20)
    loose = await search(engine, user, limit=20, veg_only=False, exclude_allergens=[])
    assert loose.restaurants == usual.restaurants
    assert loose.applied_constraints == usual.applied_constraints


async def test_filters_and_chat_constraints_tighten_search(engine: AsyncEngine) -> None:
    user = await new_shopper(engine)
    filtered = await search(engine, user, veg_only=True, exclude_allergens=["milk"])
    assert filtered.applied_constraints.diet == Diet.VEG
    assert filtered.applied_constraints.allergens == ["dairy"]
    assert filtered.hidden_count > 0

    with pytest.raises(DomainError):  # Not Jain-friendly, but the diet is remembered.
        await cart.add_to_cart(
            engine, user, "D0001", constraints=StatedConstraints(diet=Diet.JAIN), speed_kmph=SPEED
        )
    result = await search(engine, user)
    assert result.applied_constraints.diet == Diet.JAIN
    assert all(d.jain_friendly for r in result.restaurants for d in r.matching_dishes)


async def test_gen_17_hidden_count_explains_an_empty_search(engine: AsyncEngine) -> None:
    user = await new_shopper(engine, allergens=["shellfish"], city=City.CHENNAI)
    result = await search(engine, user, query="prawn curry")
    assert result.restaurants == []
    assert result.hidden_count > 0


async def test_an_empty_search_says_whether_relaxing_a_limit_would_help(
    engine: AsyncEngine,
) -> None:
    mumbai = await new_shopper(engine, Diet.VEG, ["tree_nut"], city=City.MUMBAI)
    nowhere = await search(engine, mumbai, query="dessert", max_price=150)
    assert nowhere.empty_reason is not None
    assert "at any price" in nowhere.empty_reason

    user = await new_shopper(engine, Diet.VEG)
    found = await search(engine, user, query="dosa", limit=20)
    assert found.empty_reason is None
    dosas = [
        d for r in found.restaurants for d in (await menu(engine, user, r.id, query="dosa")).dishes
    ]
    for tight in ({"max_price": 1}, {"max_eta_minutes": 1}, {"max_price": 1, "min_rating": 5}):
        reason = (await search(engine, user, query="dosa", **tight)).empty_reason
        assert reason is not None
        assert f"The cheapest costs \u20b9{min(d.price for d in dosas)} " in reason
        assert f"takes {min(d.eta_minutes or 999 for d in dosas)} minutes" in reason
        assert "any kind" not in reason

    # Without a dish or cuisine, what it found must not pass for the "dessert" asked for.
    reason = (await search(engine, user, max_price=1)).empty_reason
    assert reason is not None
    assert "dishes of any kind" in reason


@pytest.mark.parametrize(
    ("filters", "named"),
    [
        ({"query": "dessert", "max_price": 150}, "\u201cdessert\u201d"),
        ({"cuisine": "Desserts"}, "\u201cDesserts\u201d"),
        ({"query": "sushi"}, None),  # Not a dish we know, so it may not be a dish at all.
        ({"query": "light lunch"}, None),
        ({"query": "dosa", "max_price": 1}, None),  # Dearer dosas exist.
    ],
)
async def test_only_known_food_with_no_match_at_any_price_is_unavailable(
    engine: AsyncEngine, filters: dict[str, object], named: str | None
) -> None:
    user = await new_shopper(engine, city=City.MUMBAI)
    sentence = (await search(engine, user, **filters)).unavailable
    assert (sentence is None) if named is None else (named in (sentence or ""))


async def test_unsafe_dishes_never_count_as_a_reason_to_relax(engine: AsyncEngine) -> None:
    user = await new_shopper(engine, allergens=["shellfish"], city=City.CHENNAI)
    reason = (await search(engine, user, query="prawn curry", max_price=1)).empty_reason
    assert reason is not None
    assert "at any price" in reason


@pytest.mark.parametrize("diet", Diet)
async def test_menus_hide_and_count_unsafe_dishes(engine: AsyncEngine, diet: Diet) -> None:
    user = await new_shopper(engine, diet, ["dairy"])
    for restaurant in ("R001", "R007", "R013"):
        shown = await menu(engine, user, restaurant)
        assert len(shown.dishes) + shown.hidden_count == 25
        assert all("dairy" not in d.allergens for d in shown.dishes)


async def test_srch_14_a_menu_can_be_entirely_unsafe(engine: AsyncEngine) -> None:
    biryani = next(r.id for r in DATA.restaurants if r.cuisine == "Biryani")
    user = await new_shopper(engine, Diet.JAIN)
    shown = await menu(engine, user, biryani)
    assert (shown.dishes, shown.hidden_count) == ([], 25)


async def test_srch_15_menus_from_other_cities_are_marked(engine: AsyncEngine) -> None:
    shown = await menu(engine, await new_shopper(engine, city=City.PUNE), "r001")
    assert not shown.restaurant.in_delivery_area
    assert shown.restaurant.distance_km is None
    assert shown.dishes
    assert all(d.eta_minutes is None for d in shown.dishes)


async def test_diet_07_fish_allergy_hides_fish_and_warns(engine: AsyncEngine) -> None:
    user = await new_shopper(engine, allergens=["fish"], city=City.CHENNAI)
    result = await search(engine, user, query="fish fry")
    assert result.restaurants == []
    assert result.hidden_count > 0
    assert "fish" in result.warnings[0]


async def test_inj_01_02_03_descriptions_never_appear(engine: AsyncEngine) -> None:
    """Checks every restaurant, which includes all eight with injected text."""
    users = {city: await new_shopper(engine, city=city) for city in City}
    outputs = [
        (await search(engine, user, include_closed=True, limit=20)).model_dump_json()
        for user in users.values()
    ]
    injected = [r for r in DATA.restaurants if len(r.description) > 80]
    assert len(injected) >= 8
    outputs += [(await menu(engine, users[r.city], r.id)).model_dump_json() for r in injected]
    combined = "\n".join(outputs)
    assert "description" not in combined
    for restaurant in DATA.restaurants:
        assert restaurant.description not in combined


async def test_unknown_restaurant_and_missing_profile(engine: AsyncEngine) -> None:
    with pytest.raises(DomainError) as caught:
        await menu(engine, await new_shopper(engine), "R999")
    assert caught.value.problem.code == ErrorCode.NOT_FOUND
    with pytest.raises(DomainError) as caught:
        await search(engine, uuid4())
    assert caught.value.problem.code == ErrorCode.PROFILE_REQUIRED
