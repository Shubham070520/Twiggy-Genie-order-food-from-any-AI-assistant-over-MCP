"""Whether a message is a plain yes. Code decides this, never the model."""

import re
import unicodedata

# A short list on purpose: anything else, including "yes?" or "yes, but make it two", is not
# consent and is handled as an ordinary message.
APPROVED = frozenset(
    {
        "yes",
        "yeah",
        "yep",
        "ok",
        "okay",
        "confirm",
        "go ahead",
        "place the order",
        "👍",
        # Hinglish. Whole messages only: "do kar do" ("make it two") is an edit.
        "haan",
        "han",
        "haan ji",
        "haanji",
        "ji haan",
        "haan kar do",
        "haan, kar do",
        "haan order kar do",
        "haan, order kar do",
        "kar do",
        "order kar do",
        "confirm kar do",
        "theek hai",
        "thik hai",
        "हाँ",
        "हां",
        "जी हाँ",
        "जी हां",
        "हाँ कर दो",
        "हां कर दो",
        "ऑर्डर कर दो",
        "ठीक है",
    }
)
_IGNORED = re.compile(r"[.!।]")
# Skin tones and the emoji presentation selector, so every thumbs up counts.
_EMOJI_MODIFIERS = re.compile("[\U0001f3fb-\U0001f3ff\ufe0f]")
_SPACES = re.compile(r"\s+")


def _folded(text: str) -> str:
    # Hindi letters can be typed in more than one way.
    return unicodedata.normalize("NFC", text).casefold()


def is_affirmative(text: str) -> bool:
    cleaned = _EMOJI_MODIFIERS.sub("", _IGNORED.sub("", _folded(text)))
    return _SPACES.sub(" ", cleaned).strip() in APPROVED
