"""Whether a message is a plain yes. Code decides this, never the model."""

import re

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
        "haan",
        "👍",
    }
)
_IGNORED = re.compile(r"[.!]")
# Skin tones and the emoji presentation selector, so every thumbs up counts.
_EMOJI_MODIFIERS = re.compile("[\U0001f3fb-\U0001f3ff\ufe0f]")
_SPACES = re.compile(r"\s+")


def is_affirmative(text: str) -> bool:
    cleaned = _EMOJI_MODIFIERS.sub("", _IGNORED.sub("", text.casefold()))
    return _SPACES.sub(" ", cleaned).strip() in APPROVED
