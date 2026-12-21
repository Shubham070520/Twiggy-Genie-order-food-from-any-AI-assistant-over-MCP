"""Distance, travel time and delivery time."""

from collections.abc import Iterable
from math import asin, ceil, cos, radians, sin, sqrt

EARTH_RADIUS_KM = 6371.0
Point = tuple[float, float]


def distance_km(start: Point, end: Point) -> float:
    """Great-circle distance between two (latitude, longitude) points."""
    lat1, lng1, lat2, lng2 = map(radians, (*start, *end))
    a = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lng2 - lng1) / 2) ** 2
    return 2 * EARTH_RADIUS_KM * asin(sqrt(min(1.0, a)))


def travel_minutes(start: Point, end: Point, speed_kmph: float) -> int:
    return ceil(distance_km(start, end) / speed_kmph * 60)


def cart_eta(prep_minutes: Iterable[int], travel: int) -> int:
    """A kitchen cooks dishes in parallel, so the slowest one decides."""
    return max(prep_minutes) + travel
