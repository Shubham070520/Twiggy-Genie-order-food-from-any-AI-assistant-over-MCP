"""Allergen names: what people type, and what a dish name gives away.

One table serves both, so "prawns" in a profile and "Prawn Curry" on a menu both mean shellfish.
"""

import re
from collections.abc import Iterable, Sequence

from twiggy.domain.text import words
from twiggy.domain.types import Allergen

FISH = "fish"  # The dataset has no tag for it, so only names can reveal it.

_NAMES: dict[tuple[str, ...], str] = {
    (Allergen.DAIRY,): (
        "dairy, milk, doodh, lactose, casein, whey, cheese, paneer, butter, buttermilk, ghee, "
        "curd, dahi, yogurt, yoghurt, cream, malai, rasmalai, khoya, mawa, lassi, raita, kheer, "
        "kulfi, custard"
    ),
    (Allergen.EGG,): "egg, anda, ande, omelette, omelet, mayonnaise, mayo",
    (Allergen.GLUTEN,): (
        "gluten, wheat, maida, atta, barley, rye, semolina, sooji, suji, rava, bread, naan, roti, "
        "chapati, paratha, celiac, coeliac"
    ),
    (Allergen.PEANUT,): "peanut, groundnut, ground nut, moongphali, mungfali, peanut butter",
    (Allergen.SHELLFISH,): (
        "shellfish, shell fish, crustacean, mollusc, mollusk, prawn, shrimp, jhinga, crab, "
        "lobster, crayfish, squid, calamari, clam, mussel, oyster, scallop"
    ),
    (Allergen.SOY,): "soy, soya, soybean, soyabean, soy bean, soya bean, tofu, soy milk, soya milk",
    (Allergen.TREE_NUT,): (
        "tree nut, cashew, kaju, almond, badam, almond milk, cashew milk, almond butter, "
        "cashew butter, walnut, akhrot, pistachio, pista, pecan, hazelnut, macadamia, brazil nut, "
        "pine nut, chestnut"
    ),
    (Allergen.PEANUT, Allergen.TREE_NUT): "nut, dry fruit",
    (FISH,): (
        "fish, machli, machhli, salmon, tuna, pomfret, surmai, rohu, hilsa, ilish, basa, bangda, "
        "mackerel, sardine, anchovy, bombil"
    ),
    (Allergen.SHELLFISH, FISH): "seafood, sea food",
    # Not dairy, although it says milk.
    ("coconut",): "coconut milk, coconut cream",
}
_MEANING = {
    tuple(words(name)): meaning for meaning, names in _NAMES.items() for name in names.split(",")
}
_LONGEST = max(map(len, _MEANING))

# Words around an allergen, as in "no peanuts", "allergic to milk", "gluten-free" or "n/a".
_FILLER = set(
    words(
        "no not non none nil null nothing n a an the any applicable na without free from to of "
        "allergy allergic allergen intolerant intolerance i im am m have my is are product food"
    )
)


def _find(text: Sequence[str]) -> tuple[set[str], list[str]]:
    """Known allergens in a list of words, longest names first, and the words left over."""
    found: set[str] = set()
    rest: list[str] = []
    start = 0
    while start < len(text):
        for length in range(min(_LONGEST, len(text) - start), 0, -1):
            meaning = _MEANING.get(tuple(text[start : start + length]))
            if meaning:
                found.update(str(allergen) for allergen in meaning)
                start += length
                break
        else:
            rest.append(text[start])
            start += 1
    return found, rest


def normalise_allergens(values: Iterable[str]) -> tuple[str, ...]:
    """Maps free text to our allergens. Anything unknown is kept, never dropped, so we can warn."""
    result: set[str] = set()
    for value in values:
        for part in re.split(r"[,;/&+\n]|\band\b|\bor\b", value.replace("_", " "), flags=re.I):
            found, rest = _find([word for word in words(part) if word not in _FILLER])
            result |= found
            if rest:
                result.add(" ".join(rest))
    return tuple(sorted(result))


def is_known(allergen: str) -> bool:
    """True for the names in our own table, whether or not menus label them."""
    return any(allergen in meaning for meaning in _NAMES)


def is_tracked(allergen: str) -> bool:
    return allergen in set(Allergen)


def contains(allergen: str, dish_name: str, tags: Iterable[str]) -> bool:
    """Tags first. The name backs them up, and is all we have for untracked allergens."""
    if allergen in tags:
        return True
    name = words(dish_name)
    if allergen in _find(name)[0]:
        return True
    wanted = words(allergen)
    return any(
        name[start : start + len(wanted)] == wanted for start in range(len(name) - len(wanted) + 1)
    )
