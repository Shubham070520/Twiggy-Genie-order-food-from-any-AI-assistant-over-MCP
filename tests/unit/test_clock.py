from datetime import UTC, datetime, timedelta, timezone

import pytest

from evals.dataset import CITIES, DISHES, restaurant_of
from twiggy.agent.clock import _MEALS, time_line


@pytest.mark.parametrize(
    ("utc", "expected"),
    [
        ((2026, 12, 25, 2, 30), "Friday 08:00 in India, breakfast time"),
        ((2026, 12, 25, 7, 30), "Friday 13:00 in India, lunch time"),
        ((2026, 12, 25, 11, 30), "Friday 17:00 in India, evening snack time"),
        ((2026, 12, 25, 14, 30), "Friday 20:00 in India, dinner time"),
        # After midnight in India, while it is still the day before in UTC.
        ((2026, 12, 25, 20, 0), "Saturday 01:30 in India, late night time"),
    ],
)
def test_ext_06_the_time_is_indian_whatever_the_server_uses(
    utc: tuple[int, int, int, int, int], expected: str
) -> None:
    moment = datetime(*utc, tzinfo=UTC)
    assert expected in time_line(moment)
    assert time_line(moment.astimezone(timezone(timedelta(hours=-5)))) == time_line(moment)


@pytest.mark.parametrize("city", CITIES)
@pytest.mark.parametrize("ideas", {ideas for _, _, ideas in _MEALS})
def test_one_of_the_ideas_is_open_in_every_city(city: str, ideas: tuple[str, str]) -> None:
    assert any(
        idea in dish["name"].lower()
        for dish in DISHES.values()
        for idea in ideas
        if dish["veg_type"] == "veg"
        and restaurant_of(dish)["is_open"]
        and restaurant_of(dish)["city"] == city
    )
