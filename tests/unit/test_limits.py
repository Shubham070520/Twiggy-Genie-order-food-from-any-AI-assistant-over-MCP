"""Reading a price limit from what the user wrote."""

import pytest

from twiggy.domain.limits import stated_limit


@pytest.mark.parametrize(
    ("message", "limit"),
    [
        ("a dessert under 150", 150),
        ("order something spicy under 300 that arrives in 30 minutes, no peanuts", 300),
        ("Kuch teekha order karo, 300 se kam, 30 minute mein, moongphali nahi.", 300),
        ("150 se kam mein kuch meetha mangwao.", 150),
        ("200 rupees ke andar", 200),
        ("500 rupaye se zyada nahi", 500),
        ("500 tak", 500),
        ("300 से कम", 300),
        ("under Rs. 1,500", 1500),
        ("within \u20b930", 30),
        ("biryani, 250 max", 250),
        ("\u20b9300 or less", 300),
        ("don't go above 400", 400),
        ("not more than 400.", 400),
        ("my budget is \u20b9600", 600),
        ("under 500, no, under 300", 300),
    ],
)
def test_a_stated_limit_is_read(message: str, limit: int) -> None:
    assert stated_limit(message) == limit


@pytest.mark.parametrize(
    "message",
    [
        "chicken biryani for two",
        "order 10 paneer biryanis for the office",
        "under 30 minutes",
        "delivery under 60min",
        "within 30",
        "under 5 km",
        "under 400 calories",
        "anything over 300",
        "not less than 400",
        "under 200 each",  # A limit for each dish, not for the cart.
        "under 2k",
        "actually, 500 is fine",
        "yes",
    ],
)
def test_other_numbers_are_not_a_limit(message: str) -> None:
    assert stated_limit(message) is None
