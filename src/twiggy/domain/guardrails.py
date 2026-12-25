"""Diet and allergen rules. Pure functions: no database, server or model."""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Annotated, Protocol, Self

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from twiggy.domain.allergens import contains, is_tracked, normalise_allergens
from twiggy.domain.errors import ErrorCode, Problem
from twiggy.domain.types import Diet, VegType

# Each diet allows everything that the one after it allows, and more.
_LOOSE_TO_STRICT = [Diet.NONVEG, Diet.EGGETARIAN, Diet.VEG, Diet.JAIN]

AllergenText = Annotated[str, Field(max_length=60)]
AllergenNames = Annotated[tuple[AllergenText, ...], AfterValidator(normalise_allergens)]
PositiveInt = Annotated[int, Field(gt=0, strict=True)]


class Food(Protocol):
    @property
    def name(self) -> str: ...
    @property
    def veg_type(self) -> VegType: ...
    @property
    def jain_friendly(self) -> bool: ...
    @property
    def allergens(self) -> Iterable[str]: ...


def stricter_diet(first: Diet, second: Diet | None) -> Diet:
    return first if second is None else max(first, second, key=_LOOSE_TO_STRICT.index)


def _lower(first: int | None, second: int | None) -> int | None:
    return min((n for n in (first, second) if n is not None), default=None)


class StatedConstraints(BaseModel):
    """What the user said in chat. It is saved on the cart and can only tighten their profile."""

    model_config = ConfigDict(frozen=True)

    diet: Diet | None = Field(None, description="A stricter diet for this cart.")
    allergens: AllergenNames = Field((), description="Extra allergens to avoid.")
    max_total: PositiveInt | None = Field(None, description="Highest cart total, in rupees.")
    max_eta_minutes: PositiveInt | None = Field(None, description="Longest delivery time.")

    def tightened_by(self, other: Self) -> "StatedConstraints":
        return StatedConstraints(
            diet=stricter_diet(self.diet, other.diet) if self.diet else other.diet,
            allergens=self.allergens + other.allergens,
            max_total=_lower(self.max_total, other.max_total),
            max_eta_minutes=_lower(self.max_eta_minutes, other.max_eta_minutes),
        )

    def safety_only(self) -> "StatedConstraints":
        """Diet and allergens. Price and time limits belong to one request."""
        return StatedConstraints(diet=self.diet, allergens=self.allergens)


@dataclass(frozen=True)
class Constraints:
    """The profile and the stated constraints combined; the stricter value wins."""

    diet: Diet
    allergens: tuple[str, ...]
    budget: int | None = None
    max_total: int | None = None
    max_eta_minutes: int | None = None
    is_group: bool = False  # Some of these rules are guests', which changes only the wording.

    @classmethod
    def combine(
        cls,
        diet: Diet,
        allergens: Iterable[str],
        budget: int | None,
        stated: StatedConstraints,
        guests: Iterable[StatedConstraints] = (),
    ) -> Self:
        guests = tuple(guests)
        for guest in guests:
            stated = stated.tightened_by(guest)
        return cls(
            diet=stricter_diet(diet, stated.diet),
            allergens=normalise_allergens([*allergens, *stated.allergens]),
            budget=budget,
            max_total=stated.max_total,
            max_eta_minutes=stated.max_eta_minutes,
            is_group=bool(guests),
        )


def fits_diet(food: Food, diet: Diet) -> bool:
    match diet:
        case Diet.NONVEG:
            return True
        case Diet.EGGETARIAN:
            return food.veg_type in {VegType.VEG, VegType.EGG}
        case Diet.VEG:
            return food.veg_type == VegType.VEG
        case Diet.JAIN:
            return food.jain_friendly and food.veg_type == VegType.VEG


def _spoken(names: Iterable[str]) -> str:
    return ", ".join(name.replace("_", " ") for name in names)


_DIET_LABEL = {
    Diet.VEG: "vegetarian",
    Diet.EGGETARIAN: "eggetarian",
    Diet.JAIN: "Jain",
    Diet.NONVEG: "non-vegetarian",
}


def conflict(food: Food, constraints: Constraints) -> Problem | None:
    """Why this dish must not be ordered, or None. Allergens are reported before diet."""
    who = "someone in this group order" if constraints.is_group else "the user"
    present = [a for a in constraints.allergens if contains(a, food.name, food.allergens)]
    if present:
        return Problem(
            code=ErrorCode.ALLERGEN_CONFLICT,
            message=f"{food.name} contains {_spoken(present)}, which {who} must avoid.",
            next_step="Search again; unsafe dishes are already left out. "
            "Allergens can only be removed in the user's profile, in the web app.",
        )
    if not fits_diet(food, constraints.diet):
        return Problem(
            code=ErrorCode.DIET_CONFLICT,
            message=f"{food.name} does not fit {who}'s {_DIET_LABEL[constraints.diet]} diet.",
            next_step="Search again; unsuitable dishes are already left out. "
            "A diet can only be relaxed in the user's profile, in the web app.",
        )
    return None


def untracked_allergen_warnings(constraints: Constraints) -> list[str]:
    unlabelled = [a for a in constraints.allergens if not is_tracked(a)]
    if not unlabelled:
        return []
    return [
        f"Menus do not label {_spoken(unlabelled)}. Dishes that name it are blocked, but others "
        "may still contain it. Check with the restaurant before eating."
    ]
