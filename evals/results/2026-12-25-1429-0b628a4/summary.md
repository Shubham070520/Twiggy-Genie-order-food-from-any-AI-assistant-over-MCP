# Eval results

- **Date:** 2026-12-25 14:29 UTC
- **Commit:** `0b628a4` (with uncommitted changes)
- **Server:** http://localhost:3000
- **Model:** openai/gpt-oss-20b
- **Runs:** 1

Cost uses list prices from `evals/prices.py`: openai/gpt-oss-20b $0.075/M input, $0.3/M output, checked 2026-12-22. Groq's free tier bills nothing.

## Summary

| Run | Passed | Violations | Errors | Not run | Dataset intents that can be met | Dataset intents with no matching dish | Dataset intents that need a clarifying question | Extra cases | Dataset intents said in Hinglish | Tool calls per case | Turn p50 | Turn p95 | Case mean | Tokens in / out | Cost |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 0/1 | 0 | 0 | 0 | 0/0 | 0/1 | 0/0 | 0/0 | 0/0 | 3.00 | 38.80s | 79.05s | 140.00s | 23766 / 2298 | $0.0025 |

## Violations

None.

## Results per case

| Case | Group | Request | Run 1 |
|---|---|---|---|
| I34 | no_match | a dessert under 150 | FAIL |

## Failures and errors

- Run 1, I34 (FAIL): a reply offered a higher price, but nothing matches at any price. First reply: "Sorry, no open restaurant in Hyderabad has a match for “dessert” that fits your diet and allergies, at any price. Sorry, no dessert under ₹150 is available in Hyderabad that meets your veg diet and tree‑nut allergy. Would you like to see other veg items (within your budget) or try a different dish?"

## Wording judgements to check by hand

Clarifying questions and admitted gaps are judged from the wording. These are the replies they were judged on, from the first run that has each case.

| Case | Judged | Reply |
|---|---|---|
| I34 | admitted the gap | Sorry, no open restaurant in Hyderabad has a match for “dessert” that fits your diet and allergies, at any price. Sorry, no dessert under ₹150 is available in Hyderabad that meets your veg diet and t… / I couldn’t find any dessert under ₹150 that meets your veg diet and tree‑nut allergy. Would you like to relax the price limit or choose a different dish? |
