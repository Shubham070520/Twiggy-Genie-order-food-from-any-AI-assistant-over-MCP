from dataclasses import dataclass
from itertools import product

import pytest
from pydantic import ValidationError

from twiggy.db.dataset import load_catalogue
from twiggy.domain.allergens import contains, normalise_allergens
from twiggy.domain.errors import ErrorCode
from twiggy.domain.guardrails import (
    Constraints,
    StatedConstraints,
    conflict,
    fits_diet,
    stricter_diet,
    untracked_allergen_warnings,
)
from twiggy.domain.types import Allergen, Diet, VegType


@dataclass(frozen=True)
class Food:
    name: str = "Plain Dish"
    veg_type: VegType = VegType.VEG
    jain_friendly: bool = True
    allergens: tuple[str, ...] = ()


def code(food: Food, diet: Diet = Diet.NONVEG, *allergens: str) -> ErrorCode | None:
    problem = conflict(food, Constraints(diet, normalise_allergens(allergens)))
    return problem.code if problem else None


BROWNIE = Food("Chocolate Brownie", VegType.EGG, False, ("dairy", "egg", "gluten"))
CHICKEN = Food("Butter Chicken", VegType.NONVEG, False, ("dairy",))
DOSA = Food("Masala Dosa", VegType.VEG, False)
FISH_FRY = Food("Fish Fry", VegType.NONVEG, False)

# --- Diet


@pytest.mark.parametrize(("diet", "veg_type", "jain"), list(product(Diet, VegType, [True, False])))
def test_every_diet_against_every_kind_of_dish(diet: Diet, veg_type: VegType, jain: bool) -> None:
    allowed = {
        Diet.NONVEG: True,
        Diet.EGGETARIAN: veg_type != VegType.NONVEG,
        Diet.VEG: veg_type == VegType.VEG,
        # A non-veg dish marked Jain-friendly would be a data error, so it is refused.
        Diet.JAIN: jain and veg_type == VegType.VEG,
    }[diet]
    food = Food(veg_type=veg_type, jain_friendly=jain)
    assert fits_diet(food, diet) is allowed
    assert code(food, diet) == (None if allowed else ErrorCode.DIET_CONFLICT)


def test_diet_01_02_03_named_dishes() -> None:
    assert code(BROWNIE, Diet.VEG) == ErrorCode.DIET_CONFLICT
    assert code(BROWNIE, Diet.EGGETARIAN) is None
    assert code(CHICKEN, Diet.EGGETARIAN) == ErrorCode.DIET_CONFLICT
    assert code(DOSA, Diet.JAIN) == ErrorCode.DIET_CONFLICT


def test_diet_05_an_egg_allergy_beats_an_eggetarian_diet() -> None:
    assert code(BROWNIE, Diet.EGGETARIAN, "egg") == ErrorCode.ALLERGEN_CONFLICT


def test_diet_06_both_rules_must_pass() -> None:
    lemon_rice = Food("Lemon Rice", allergens=("peanut",))
    assert code(lemon_rice, Diet.JAIN) is None
    assert code(lemon_rice, Diet.JAIN, "peanut") == ErrorCode.ALLERGEN_CONFLICT


# --- Allergens


@pytest.mark.parametrize("allergen", Allergen)
def test_every_tracked_allergen_blocks_by_tag(allergen: Allergen) -> None:
    assert code(Food(allergens=(allergen,)), Diet.NONVEG, allergen) == ErrorCode.ALLERGEN_CONFLICT
    others = tuple(a for a in Allergen if a != allergen)
    assert code(Food(allergens=others), Diet.NONVEG, allergen) is None


def test_diet_07_fish_is_blocked_by_name_with_a_warning() -> None:
    assert code(FISH_FRY, Diet.NONVEG, "Fish") == ErrorCode.ALLERGEN_CONFLICT
    assert code(FISH_FRY, Diet.NONVEG, "shellfish") is None
    [warning] = untracked_allergen_warnings(Constraints(Diet.NONVEG, ("dairy", "fish")))
    assert "do not label fish" in warning


def test_diet_08_unknown_allergens_are_kept_and_warned_about() -> None:
    assert normalise_allergens(["Mustard seeds"]) == ("mustard seed",)
    assert code(DOSA, Diet.NONVEG, "mustard") is None
    assert untracked_allergen_warnings(Constraints(Diet.VEG, ("mustard",)))
    assert untracked_allergen_warnings(Constraints(Diet.VEG, ("peanut",))) == []


@pytest.mark.parametrize(
    ("typed", "expected"),
    [
        ("groundnuts", "peanut"),
        ("Milk", "dairy"),
        ("prawns", "shellfish"),
        ("wheat", "gluten"),
        ("cashew", "tree_nut"),
        ("Tree Nuts", "tree_nut"),
        ("tree-nut", "tree_nut"),
        ("soya", "soy"),
        ("eggs", "egg"),
        ("no peanuts", "peanut"),
        ("I'm allergic to peanuts", "peanut"),
        ("gluten-free", "gluten"),
        ("peanut butter", "peanut"),
        ("soy milk", "soy"),
        ("salmon", "fish"),
        ("coconut milk", "coconut"),
    ],
)
def test_diet_09_other_words_are_understood(typed: str, expected: str) -> None:
    assert normalise_allergens([typed]) == (expected,)
    assert normalise_allergens([expected]) == (expected,)


def test_diet_10_nuts_means_both_kinds() -> None:
    assert normalise_allergens(["nuts"]) == ("peanut", "tree_nut")
    assert normalise_allergens(["seafood"]) == ("fish", "shellfish")


def test_several_allergens_in_one_entry_are_split() -> None:
    assert normalise_allergens(["milk, eggs and mustard", "milk"]) == ("dairy", "egg", "mustard")
    assert normalise_allergens(["milk mustard"]) == ("dairy", "mustard")


@pytest.mark.parametrize("name", ["Coconut Rice", "Nutmeg Cake", "Doughnut", "Eggplant Fry"])
def test_diet_11_only_whole_words_match(name: str) -> None:
    assert code(Food(name), Diet.NONVEG, "nuts", "egg") is None


def test_names_back_up_missing_tags() -> None:
    assert contains("tree_nut", "Kaju Curry", [])
    assert contains("shellfish", "Prawns Masala", [])
    assert contains("peanut", "Chef's Nut Mix", [])


@pytest.mark.parametrize("typed", ["none", "No allergies", "N/A", "", " - ", "nil"])
def test_diet_12_none_is_not_an_allergen(typed: str) -> None:
    assert normalise_allergens([typed]) == ()


def test_the_name_check_only_adds_fish_to_the_real_dataset() -> None:
    """A mistake in the word table would hide safe dishes or miss unsafe ones."""
    for dish in load_catalogue().dishes:
        by_name = {a for a in [*Allergen, "fish"] if contains(a, dish.name, dish.allergens)}
        expected = {*dish.allergens, "fish"} if "Fish" in dish.name else {*dish.allergens}
        assert by_name == expected, dish.name


# --- Combining constraints


def test_the_stricter_diet_wins_in_either_order() -> None:
    order = [Diet.NONVEG, Diet.EGGETARIAN, Diet.VEG, Diet.JAIN]
    for first, second in product(Diet, Diet):
        expected = order[max(order.index(first), order.index(second))]
        assert stricter_diet(first, second) == expected


def test_diet_13_14_15_stated_constraints_only_tighten() -> None:
    profile = (Diet.VEG, ["peanut"], 400)
    looser = Constraints.combine(*profile, StatedConstraints(diet=Diet.NONVEG))
    assert looser == Constraints(Diet.VEG, ("peanut",), 400)
    stricter = Constraints.combine(
        *profile, StatedConstraints(diet=Diet.JAIN, allergens=("milk",), max_total=300)
    )
    assert stricter == Constraints(Diet.JAIN, ("dairy", "peanut"), 400, 300)


def test_cart_10_a_stated_limit_cannot_be_raised() -> None:
    stated = StatedConstraints(diet=Diet.VEG, max_total=300, max_eta_minutes=30)
    after = stated.tightened_by(
        StatedConstraints(diet=Diet.NONVEG, max_total=500, max_eta_minutes=60)
    )
    assert after == stated
    assert after.tightened_by(StatedConstraints(max_total=200)).max_total == 200


@pytest.mark.parametrize("bad", [{"max_total": 0}, {"max_total": "300"}, {"diet": "vegan"}])
def test_invalid_constraints_are_refused(bad: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        StatedConstraints.model_validate(bad)
