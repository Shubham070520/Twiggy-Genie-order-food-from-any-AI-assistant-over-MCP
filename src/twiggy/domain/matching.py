"""Matching a search query to dish, cuisine and restaurant names.

Queries are compared in Python and never become part of an SQL pattern.
"""

from collections.abc import Callable, Iterable, Sequence

from twiggy.domain.records import DishRecord
from twiggy.domain.text import words
from twiggy.domain.types import VegType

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


def _has_word(wanted: str, present: Sequence[str]) -> bool:
    """Longer words may be cut short, so "choco" finds "Chocolate"."""
    return any(word == wanted or (len(wanted) >= 3 and word.startswith(wanted)) for word in present)
