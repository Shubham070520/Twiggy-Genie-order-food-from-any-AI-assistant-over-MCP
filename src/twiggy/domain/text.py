"""Splitting text into comparable words, and cleaning names from the dataset."""

import unicodedata

MAX_NAME_LENGTH = 80
_MARKUP = set("<>[]{}`*_#|\\~")


def _singular(word: str) -> str:
    """Rough, but both sides of every comparison go through it."""
    if not word.isascii() or len(word) < 4:
        return word
    if word.endswith("ies"):
        return word[:-3] + "y"
    if word.endswith(("oes", "shes", "ches", "xes", "sses")):
        return word[:-2]
    if word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def words(text: str) -> list[str]:
    """Lower-case, singular words. Punctuation and emoji only separate words."""
    folded = unicodedata.normalize("NFKC", text).casefold()
    # Marks are kept because Indian scripts write vowels with them.
    spaced = "".join(
        c if unicodedata.category(c)[0] in "LNM" else "" if unicodedata.category(c) == "Cf" else " "
        for c in folded
    )
    return [_singular(word) for word in spaced.split()]


def clean_name(name: str) -> str:
    """Dataset names reach the model, so remove markup and hidden characters and cap the length."""
    kept = "".join(
        ""
        if unicodedata.category(c) == "Cf"
        else " "
        if c in _MARKUP or unicodedata.category(c)[0] == "C"
        else c
        for c in name
    )
    return " ".join(kept.split())[:MAX_NAME_LENGTH].rstrip()
