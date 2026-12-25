"""The time of day in India, and what people tend to eat then."""

from datetime import UTC, datetime, timedelta, timezone

# India has one time zone and no daylight saving, so no time zone database is needed.
INDIA = timezone(timedelta(hours=5, minutes=30), "IST")

# (first hour, name, dishes that suit it). Each lasts until the next one starts. Menus differ by
# city, so the two ideas are chosen to leave no city without a dish.
_MEALS = (
    (0, "late night", ("idli", "fried rice")),
    (5, "breakfast", ("masala dosa", "aloo paratha")),
    (11, "lunch", ("veg thali", "chole bhature")),
    (16, "evening snack", ("pani puri", "medu vada")),
    (19, "dinner", ("biryani", "paneer butter masala")),
    (23, "late night", ("idli", "fried rice")),
)


def now() -> datetime:
    return datetime.now(UTC)


def time_line(moment: datetime) -> str:
    """One line for the model. The server's own time zone never matters."""
    local = moment.astimezone(INDIA)
    _, meal, ideas = next(m for m in reversed(_MEALS) if m[0] <= local.hour)
    return (
        f"Time: {local:%A %H:%M} in India, {meal} time. Only if the user names no dish, cuisine "
        f"or meal, look first for something that suits it, such as {ideas[0]}, or {ideas[1]} if "
        "this city has none."
    )
