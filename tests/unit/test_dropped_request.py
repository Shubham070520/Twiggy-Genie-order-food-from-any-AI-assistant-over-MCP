"""Reading the request: what a search left out as unsafe, plurals, and how many were asked for."""

import pytest

from twiggy.domain.matching import asked_quantity, dropped_request, search_words
from twiggy.domain.types import Diet

NONVEG, VEG, EGG = Diet.NONVEG, Diet.VEG, Diet.EGGETARIAN


@pytest.mark.parametrize(
    ("message", "query", "diet", "allergens", "said"),
    [
        ("egg fried rice please", "fried rice", NONVEG, ["egg"], "your allergies rule out egg"),
        ("Ek anda fried rice", "fried rice", NONVEG, ["egg"], "your allergies rule out egg"),
        ("cashew curry", "curry", NONVEG, ["tree_nut"], "your allergies rule out tree nut"),
        ("mushroom rice", "rice", VEG, ["mushroom"], "your allergies rule out mushroom"),
        ("murgh biryani", "biryani", VEG, [], "your diet rules out chicken"),
        ("egg biryani", "biryani", VEG, [], "your diet rules out egg"),
        ("egg biryani", "biryani", EGG, [], None),
        ("egg fried rice", "fried rice", NONVEG, [], None),
        # The whole request was searched for, or something else was.
        ("egg fried rice", "egg fried rice", NONVEG, ["egg"], None),
        ("egg fried rice", "dosa", NONVEG, ["egg"], None),
        ("egg fried rice", "", NONVEG, ["egg"], None),
        # Ruled out by the user, or in another part of the message.
        ("fried rice without egg", "fried rice", NONVEG, ["egg"], None),
        ("I'm allergic to egg, fried rice please", "fried rice", NONVEG, ["egg"], None),
        ("fried rice, anda nahi", "fried rice", NONVEG, ["egg"], None),
        # Peanut butter is not dairy.
        ("peanut butter toast", "toast", NONVEG, ["dairy"], None),
    ],
)
def test_what_was_dropped(
    message: str, query: str, diet: Diet, allergens: list[str], said: str | None
) -> None:
    assert dropped_request(message, search_words(query), diet, allergens) == said


def test_a_plural_is_the_same_word() -> None:
    assert search_words("paneer biryanis") == search_words("paneer biryani")
    assert search_words("idlis") == search_words("idly")


@pytest.mark.parametrize(
    ("message", "dish", "quantity"),
    [
        ("order 10 paneer biryanis for the office", "paneer biryani", 10),
        ("two plates of masala dosa", "masala dosa", 2),
        ("Do biryani chahiye", "biryani", 2),
        ("teen egg rolls mangwao", "egg roll", 3),
        # Other numbers, and "do" as in "send".
        ("bhej do biryani", "biryani", None),
        ("a dessert under 150", "dessert", None),
        ("biryani in 30 minutes", "biryani", None),
        ("200 biryanis", "biryani", None),
        ("1 biryani", "biryani", None),
        ("2 dosas", "biryani", None),
    ],
)
def test_how_many_were_asked_for(message: str, dish: str, quantity: int | None) -> None:
    assert asked_quantity(message, search_words(dish)) == quantity
