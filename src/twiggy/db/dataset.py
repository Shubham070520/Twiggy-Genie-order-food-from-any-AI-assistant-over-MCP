"""Reads the provided dataset and refuses anything unexpected."""

import json
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from twiggy.domain.types import Allergen, City, VegType

DATASET_DIR = Path("data/twiggy_genie_v1")

ShortText = Annotated[str, Field(min_length=1, max_length=80, pattern=r"^\S(.*\S)?$")]
Rating = Annotated[float, Field(ge=0, le=5)]


class DatasetError(Exception):
    """Names the rows that need fixing."""


class _Row(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class RestaurantRow(_Row):
    id: Annotated[str, Field(pattern=r"^R\d{3}$")]
    name: ShortText
    city: City
    cuisine: ShortText
    description: Annotated[str, Field(max_length=1000)]
    # The bounds of India, which catches swapped coordinates.
    lat: Annotated[float, Field(ge=6, le=38)]
    lng: Annotated[float, Field(ge=68, le=98)]
    rating: Rating
    open_hours: Annotated[str, Field(pattern=r"^\d{2}:\d{2}-\d{2}:\d{2}$")]
    is_open: bool
    price_band: Annotated[int, Field(ge=1, le=4)]


class DishRow(_Row):
    id: Annotated[str, Field(pattern=r"^D\d{4}$")]
    restaurant_id: str
    name: ShortText
    veg_type: VegType
    jain_friendly: bool
    # The dataset README says 1 to 5, but 430 dishes have level 0.
    spice_level: Annotated[int, Field(ge=0, le=5)]
    allergens: list[Allergen]
    price: Annotated[int, Field(gt=0)]
    prep_minutes: Annotated[int, Field(gt=0)]
    rating: Rating


@dataclass(frozen=True)
class Catalogue:
    restaurants: Sequence[RestaurantRow]
    dishes: Sequence[DishRow]

    def city_centres(self) -> dict[City, tuple[float, float]]:
        centres = {}
        for city in City:
            points = [(r.lat, r.lng) for r in self.restaurants if r.city == city]
            if points:
                centres[city] = (
                    sum(lat for lat, _ in points) / len(points),
                    sum(lng for _, lng in points) / len(points),
                )
        return centres


def _read[RowT: _Row](path: Path, row_type: type[RowT]) -> list[RowT]:
    try:
        raw = path.read_bytes()
        rows: Any = json.loads(raw)
    except (OSError, ValueError) as error:
        raise DatasetError(f"{path.name} could not be read: {error}") from error
    try:
        return TypeAdapter(list[row_type]).validate_json(raw)  # type: ignore[valid-type]
    except ValidationError as error:
        problems = []
        for issue in error.errors(include_input=False)[:10]:
            if not issue["loc"]:
                raise DatasetError(f"{path.name}: {issue['msg']}") from None
            index, *field = issue["loc"]
            row = rows[index]
            name = row.get("id", f"row {index}") if isinstance(row, dict) else f"row {index}"
            problems.append(f"  {name} {'.'.join(map(str, field))}: {issue['msg']}")
        raise DatasetError(
            f"{path.name} has {error.error_count()} problems, starting with:\n"
            + "\n".join(problems)
        ) from None


def _repeated(ids: Sequence[str]) -> list[str]:
    return [item for item, count in Counter(ids).items() if count > 1]


def load_catalogue(folder: Path = DATASET_DIR) -> Catalogue:
    restaurants = _read(folder / "restaurants.json", RestaurantRow)
    dishes = _read(folder / "dishes.json", DishRow)

    problems = [
        f"  {item} appears more than once"
        for item in _repeated([r.id for r in restaurants]) + _repeated([d.id for d in dishes])
    ]
    known = {r.id for r in restaurants}
    problems += [
        f"  {d.id} belongs to unknown restaurant {d.restaurant_id}"
        for d in dishes
        if d.restaurant_id not in known
    ]
    if not restaurants or not dishes:
        problems.append("  there are no restaurants or no dishes")
    if problems:
        raise DatasetError("The dataset is inconsistent:\n" + "\n".join(problems[:10]))
    return Catalogue(restaurants, dishes)
