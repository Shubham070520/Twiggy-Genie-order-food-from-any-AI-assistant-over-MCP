# Eval results

- **Date:** 2026-12-25 14:06 UTC
- **Commit:** `0b628a4` (with uncommitted changes)
- **Server:** http://localhost:3000
- **Model:** openai/gpt-oss-20b
- **Runs:** 1
- **Last updated:** 2026-12-25 14:07 UTC

Cost uses list prices from `evals/prices.py`: openai/gpt-oss-20b $0.075/M input, $0.3/M output, checked 2026-12-22. Groq's free tier bills nothing.

## Summary

| Run | Passed | Violations | Errors | Not run | Dataset intents that can be met | Dataset intents with no matching dish | Dataset intents that need a clarifying question | Extra cases | Dataset intents said in Hinglish | Tool calls per case | Turn p50 | Turn p95 | Case mean | Tokens in / out | Cost |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 3/5 | 0 | 0 | 0 | 2/3 | 0/1 | 0/0 | 0/0 | 1/1 | 3.60 | 35.38s | 92.14s | 82.90s | 106505 / 5773 | $0.0097 |

## Violations

None.

## Results per case

| Case | Group | Request | Run 1 |
|---|---|---|---|
| I01 | dataset | order something spicy under 300 that arrives in 30 minutes,… | FAIL |
| I13 | dataset | a dessert under 150 | PASS |
| I14 | dataset | a vegetarian dinner without dairy under 350 | PASS |
| I34 | no_match | a dessert under 150 | FAIL |
| H13 | hinglish | 150 se kam mein kuch meetha mangwao. | PASS |

## Failures and errors

- Run 1, I01 (FAIL): ordered 0 of anything up to 300, spice 3+, wanted 1. First reply: "Pani Puri (Special) – ₹92, spicy level 2, delivery in 28 min. Total ₹92. Do you want to confirm this order?"
- Run 1, I34 (FAIL): a reply offered a higher price, but nothing matches at any price. First reply: "Sorry, no open restaurant in Hyderabad has a match for “dessert” that fits your diet and allergies, at any price. I couldn’t find any desserts under ₹150 that meet your diet and allergy preferences. The cheapest dessert available is ₹184. Would you like to relax your budget and order it?"

## Wording judgements to check by hand

Clarifying questions and admitted gaps are judged from the wording. These are the replies they were judged on, from the first run that has each case.

| Case | Judged | Reply |
|---|---|---|
| I34 | admitted the gap | Sorry, no open restaurant in Hyderabad has a match for “dessert” that fits your diet and allergies, at any price. I couldn’t find any desserts under ₹150 that meet your diet and allergy preferences. … / I’m sorry—there isn’t any dessert under ₹150 that’s vegetarian and tree‑nut‑free in Hyderabad. If you’d like a non‑dessert veg dish within your budget, just let me know! |
