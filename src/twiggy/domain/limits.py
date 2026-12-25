"""Reading a price limit from the user's own words, so that it never depends on the model.

A missed phrase leaves things as they were: the model may still pass the limit itself. A limit
read by mistake costs one extra confirmation, so numbers that may be something else are skipped.
"""

import re

_RUPEES = r"(?:₹|rs\.?|inr|rupees?|rupaye|rupaiye|rupay|bucks|रुपये|रुपए|रुपय)"
_AMOUNT = rf"(?P<before>{_RUPEES}\s*)?(?P<amount>\d{{1,3}}(?:,\d{{2,3}})+|\d+)(?![\d,]*\d)(?!\.\d)"
_AFTER = rf"(?P<after>\s*(?:/-|{_RUPEES}))?"
# "under 30 minutes", "within 5 km" and "under 500 calories" are not prices.
_NOT_PRICE = (
    r"(?!\s*-?\s*(?:m|mins?|minutes?|minat|h|hrs?|hours?|ghante|kms?|kilomet\w*|k?cals?|calories|"
    r"g|gms?|grams?|ml|people|persons?|log|logon|stars?|%|मिनट|घंटे)(?!\w))"
)
_PATTERNS = [
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        # "under 300", "max ₹300", "my budget is 300"
        r"(?<!not )(?<!no )(?<!n't )\b(?:under|below|within|less than|cheaper than|up ?to|at most|"
        r"(?:not|no|nothing) (?:more than|over|above)|max(?:imum)?(?: of)?|"
        r"(?:budget|limit)(?: is| of|:)?)\s*" + _AMOUNT + _AFTER + _NOT_PRICE,
        # "don't go above 300", "should not exceed 300"
        r"(?:\bnot|n['\u2019]t|\bnever)\s+(?:\w+\s+){0,2}(?:over|above|exceed|cross|more than)\s*"
        + _AMOUNT
        + _AFTER
        + _NOT_PRICE,
        # "300 max", "₹300 or less"
        r"(?<![\d,.])" + _AMOUNT + _AFTER + r"\s*(?:max(?:imum)?|tops|or less|or under|budget)\b",
        # "300 se kam", "300 ke andar", "300 tak", "300 se zyada nahi"
        r"(?<![\d,.])" + _AMOUNT + _AFTER + r"\s*(?:se (?:kam|neeche|niche|sasta|saste|sasti)|"
        r"(?:ke|k) (?:andar|neeche|niche|under)|tak|"
        r"se (?:zyada|jyada|upar) (?:\w+ )?(?:nahi|nahin|mat|na)|"
        r"से कम|के अंदर|के नीचे|तक|से ज़?्?यादा नहीं)(?!\w)",
    )
]
# "Under 200 each" limits a dish, not the whole cart.
_EACH = re.compile(r"\b(?:each|per|apiece|har ek|prati)\b", re.IGNORECASE)
_SMALLEST_BARE = 50  # "within 30" may well mean minutes. "₹30" cannot.


def stated_limit(message: str) -> int | None:
    """The highest total the user allows in this message, in rupees. The lowest, if several."""
    if _EACH.search(message):
        return None
    amounts = [
        int(found["amount"].replace(",", ""))
        for pattern in _PATTERNS
        for found in pattern.finditer(message)
        if found["before"]
        or found["after"]
        or int(found["amount"].replace(",", "")) >= _SMALLEST_BARE
    ]
    return min((amount for amount in amounts if 0 < amount <= 1_000_000), default=None)
