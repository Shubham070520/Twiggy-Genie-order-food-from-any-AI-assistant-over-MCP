"""List prices for the chat models, since Groq does not report cost. Check them before quoting.

Prices are US dollars per million tokens. A model missing here has an unknown cost, not zero.
On Groq's free tier nothing is billed; this is what the same usage would cost on a paid plan.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Price:
    input_per_million: float
    output_per_million: float
    checked: str
    source: str


PRICES: dict[str, Price] = {
    "openai/gpt-oss-20b": Price(0.075, 0.30, "2026-12-22", "https://groq.com/pricing"),
}


def cost(model: str, prompt_tokens: int | None, completion_tokens: int | None) -> float | None:
    """Dollars for this usage, or None if the model's price or the usage is unknown."""
    price = PRICES.get(model)
    if price is None or prompt_tokens is None or completion_tokens is None:
        return None
    return (
        prompt_tokens * price.input_per_million + completion_tokens * price.output_per_million
    ) / 1_000_000
