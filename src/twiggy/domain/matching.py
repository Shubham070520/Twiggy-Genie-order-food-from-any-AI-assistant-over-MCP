"""Matching a search query to dish, cuisine and restaurant names.

Queries are compared in Python and never become part of an SQL pattern.
"""

import re
from collections.abc import Callable, Iterable, Sequence
from itertools import pairwise

from twiggy.domain.allergens import normalise_allergens
from twiggy.domain.records import DishRecord
from twiggy.domain.text import words
from twiggy.domain.types import MAX_DISH_QUANTITY, Diet, VegType

_SPELLINGS = {
    variant: usual
    for usual, variants in {
        "biryani": "biriyani briyani biriani biryiani",
        "paneer": "panner panir panneer",
        "dosa": "dosai",
        "idli": "idly",
        "vada": "wada vadai",
        "paratha": "parantha prantha parotha",
        "chole": "chhole chola",
        "schezwan": "szechuan szechwan schezuan sichuan",
        "prawn": "shrimp jhinga",
        # Hinglish words for what the menus call something else.
        "chicken": "murgh murg murga",
        "egg": "anda ande",
        "fish": "machli machhli",
        "spicy": "teekha tikha teekhi",
        "dessert": "meetha mithai sweet",
        "veg": "vegetarian veggie vegetable shakahari",
    }.items()
    for variant in words(variants)
}
_FILLER = set(
    words(
        "a an the and or with for from of in me i want get order please some something food dish "
        "meal item restaurant place nice good best breakfast lunch dinner snack "
        "mujhe humko chahiye khana kuch koi mangwao mangao dena"
    )
)
_NUMBERS = {
    word: number
    for number, names in {
        2: "two do",
        3: "three teen",
        4: "four char chaar",
        5: "five paanch panch",
        6: "six chhe",
        7: "seven saat",
        8: "eight aath",
        9: "nine nau",
        10: "ten das",
        12: "dozen",
    }.items()
    for word in words(names)
}
_PORTIONS = set(words("x plate portion serving box packet piece pc"))
# Words that describe a dish without appearing in its name.
_DESCRIBES: dict[str, Callable[[DishRecord], bool]] = {
    "veg": lambda dish: dish.veg_type == VegType.VEG,
    "nonveg": lambda dish: dish.veg_type == VegType.NONVEG,
    "jain": lambda dish: dish.jain_friendly,
    "spicy": lambda dish: dish.spice_level >= 3,
}


def search_words(query: str) -> list[str]:
    """The words worth matching. An empty list means there is no query."""
    result: list[str] = []
    for word in words(query):
        usual = _SPELLINGS.get(word, word)
        if usual == "veg" and result and result[-1] == "non":
            result[-1] = "nonveg"
        elif usual not in _FILLER:
            result.append(usual)
    return result


def asked_quantity(message: str, dish: Sequence[str]) -> int | None:
    """How many the user asked for, from a number right before the dish: "10 paneer biryanis"."""
    asked = [word for word in search_words(message) if word not in _PORTIONS]
    for index, (number, following) in enumerate(pairwise(asked)):
        if number == "do" and index:
            continue  # "bhej do biryani" means "send biryani", not two of them.
        count = int(number) if number.isdecimal() else _NUMBERS.get(number, 0)
        if following in dish and 2 <= count <= MAX_DISH_QUANTITY:
            return count
    return None


def name_matches(wanted: Sequence[str], name: str) -> bool:
    return all(_has_word(word, words(name)) for word in wanted)


def dish_matches(wanted: Sequence[str], dish: DishRecord, cuisine: str) -> bool:
    present = words(f"{dish.name} {cuisine}")
    return all(
        _has_word(word, present) or (word in _DESCRIBES and _DESCRIBES[word](dish))
        for word in wanted
    )


def all_known(wanted: Sequence[str], names: Iterable[str]) -> bool:
    """True if every word appears in some dish or cuisine name, so "dessert" but not "light"."""
    present = {word for name in names for word in words(name)}
    return bool(wanted) and all(_has_word(word, tuple(present)) for word in wanted)


_CLAUSE = re.compile(r"[.,;:!?\n]|\bbut\b", re.IGNORECASE)
# With one of these, the user is ruling the food out, not asking for it. "t" is from "don't".
_RULED_OUT = set(words("no not t without free allergic allergy avoid except nahi nahin bina"))
_MEAT = {"chicken", "mutton", "lamb", "fish", "prawn", "meat", "keema"}


def dropped_request(
    message: str, searched: Sequence[str], diet: Diet, allergens: Iterable[str]
) -> str | None:
    """What the user asked for that a search left out because they must not eat it.

    "egg fried rice" searched as "fried rice" finds a safe dish, but not the one asked for.
    """
    for clause in _CLAUSE.split(message):
        asked = search_words(clause)
        if not searched or not set(searched) <= set(asked) or _RULED_OUT & set(words(clause)):
            continue
        extra = {*normalise_allergens([clause]), *asked}
        extra -= {*normalise_allergens([" ".join(searched)]), *searched}
        avoided = sorted(extra & set(allergens))
        if avoided:
            return f"your allergies rule out {_listed(avoided)}"
        unfit = set() if diet == Diet.NONVEG else set(_MEAT)
        if diet in {Diet.VEG, Diet.JAIN}:
            unfit.add("egg")
        if extra & unfit:
            return f"your diet rules out {_listed(sorted(extra & unfit))}"
    return None


def _listed(names: Sequence[str]) -> str:
    return " and ".join(name.replace("_", " ") for name in names)


def _has_word(wanted: str, present: Sequence[str]) -> bool:
    """Longer words may be cut short, so "choco" finds "Chocolate"."""
    return any(word == wanted or (len(wanted) >= 3 and word.startswith(wanted)) for word in present)
