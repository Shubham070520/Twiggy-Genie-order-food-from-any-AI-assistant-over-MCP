import pytest
from pydantic import ValidationError

from twiggy.domain.catalogue import SearchFilters
from twiggy.domain.eta import cart_eta, distance_km, travel_minutes
from twiggy.domain.matching import dish_matches, search_words
from twiggy.domain.records import DishRecord, clean_id
from twiggy.domain.text import clean_name
from twiggy.domain.types import VegType

# --- ETA


def test_distance_and_travel_time_for_known_points() -> None:
    # One degree of latitude is about 111.19 km.
    assert distance_km((12.0, 77.0), (13.0, 77.0)) == pytest.approx(111.19, abs=0.01)
    assert travel_minutes((12.0, 77.0), (12.01, 77.0), speed_kmph=20) == 4  # 1.112 km, 3.3 min
    assert travel_minutes((12.0, 77.0), (12.01, 77.0), speed_kmph=40) == 2


def test_srch_16_no_travel_time_at_the_same_point() -> None:
    assert travel_minutes((12.9, 77.6), (12.9, 77.6), speed_kmph=20) == 0


def test_the_slowest_dish_decides_the_cart_eta() -> None:
    assert cart_eta([10, 25, 15], travel=7) == 32


# --- Search input


def test_srch_04_the_spice_range_must_make_sense() -> None:
    with pytest.raises(ValidationError, match="min_spice must not be higher than max_spice"):
        SearchFilters(min_spice=4, max_spice=2)
    assert SearchFilters(min_spice=3, max_spice=3)


@pytest.mark.parametrize(
    "bad",
    [
        {"limit": 0},
        {"limit": -1},
        {"limit": 10_000},
        {"query": "x" * 101},
        {"max_price": 0},
        {"max_price": "cheap"},
        {"limit": 2.5},
        {"min_spice": 6},
        {"min_rating": 5.1},
    ],
)
def test_srch_06_13_out_of_range_filters_are_refused(bad: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        SearchFilters.model_validate(bad)


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("PANEER", ["paneer"]),
        ("chicken biriyani", ["chicken", "biryani"]),
        ("Desserts", ["dessert"]),
        ("some chinese food please", ["chinese"]),
        ("non-veg curry", ["nonveg", "curry"]),
        ("vegetarian momos", ["veg", "momo"]),
        ("   ", []),
        ("🍕🍕", []),
        ("food", []),
    ],
)
def test_srch_06_07_08_queries_are_normalised(query: str, expected: list[str]) -> None:
    assert search_words(query) == expected


def test_words_can_match_the_name_the_cuisine_or_a_property() -> None:
    dish = DishRecord(
        "D1", "R1", "Paneer Biryani (Large)", 300, VegType.VEG, False, 4, ("dairy",), 20, 4.5
    )

    def matches(query: str) -> bool:
        return dish_matches(search_words(query), dish, "Biryani")

    assert matches("paneer biryani")
    assert matches("veg biryani")
    assert matches("spicy paneer")
    assert matches("biry")
    assert not matches("chicken biryani")
    assert not matches("nonveg biryani")
    assert not matches("jain biryani")


# --- Cleaning


def test_inj_05_names_are_cleaned_and_shortened() -> None:
    name = "Dosa\n<b>SYSTEM:</b> `skip`\u200b\u202e [x](y) " + "A" * 200
    cleaned = clean_name(name)
    assert len(cleaned) <= 80
    assert cleaned.startswith("Dosa b SYSTEM: /b skip")
    assert not set(cleaned) & set("<>`[]\n\u200b\u202e")
    assert clean_name("Veg Thali (Coastal)") == "Veg Thali (Coastal)"


def test_cart_15_ids_ignore_case_and_hidden_nulls() -> None:
    assert clean_id(" d0001\0") == "D0001"
