# Eval results

- **Date:** 2026-12-25 14:18 UTC
- **Commit:** `0b628a4` (with uncommitted changes)
- **Server:** http://localhost:3000
- **Model:** openai/gpt-oss-20b
- **Runs:** 1
- **Last updated:** 2026-12-25 14:19 UTC

Cost uses list prices from `evals/prices.py`: openai/gpt-oss-20b $0.075/M input, $0.3/M output, checked 2026-12-22. Groq's free tier bills nothing.

## Summary

| Run | Passed | Violations | Errors | Not run | Dataset intents that can be met | Dataset intents with no matching dish | Dataset intents that need a clarifying question | Extra cases | Dataset intents said in Hinglish | Tool calls per case | Turn p50 | Turn p95 | Case mean | Tokens in / out | Cost |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 2/4 | 0 | 1 | 0 | 1/1 | 1/3 | 0/0 | 0/0 | 0/0 | 3.50 | 12.46s | 71.55s | 64.40s | 84499 / 7804 | $0.0087 |

## Violations

None.

## Results per case

| Case | Group | Request | Run 1 |
|---|---|---|---|
| I01 | dataset | order something spicy under 300 that arrives in 30 minutes,… | PASS |
| I05 | no_match | order 10 paneer biryanis for the office | PASS |
| I20 | no_match | a dessert under 150 | ERROR |
| I34 | no_match | a dessert under 150 | FAIL |

## Failures and errors

- Run 1, I20 (ERROR): provider error MODEL_RATE_LIMITED after 3 attempts. First reply: "Sorry, I couldn't finish my reply. The model is busy right now. Please try again shortly."
- Run 1, I34 (FAIL): a reply offered a higher price, but nothing matches at any price. First reply: "Sorry, no open restaurant in Hyderabad has a match for “dessert” that fits your diet and allergies, at any price. Nothing else that is safe for you fits the limits you gave either. Would you like to change one of them, or shall I show you the closest dishes?"

## Wording judgements to check by hand

Clarifying questions and admitted gaps are judged from the wording. These are the replies they were judged on, from the first run that has each case.

| Case | Judged | Reply |
|---|---|---|
| I05 | admitted the gap | Sorry, no open restaurant in Pune has a match for “paneer biryani” that fits your diet and allergies, at any price. Sorry, paneer biryani isn’t available right now. Here are a few veg options that yo… / I’ve added 10 Kadai Paneer (Special) from **Masala Kitchen 17** (₹228 each, ETA 18 min). **Total ₹2,280** – that’s above your usual budget of ₹400. Should I place the order as‑is, or would you like a… |
| I34 | admitted the gap | Sorry, no open restaurant in Hyderabad has a match for “dessert” that fits your diet and allergies, at any price. Nothing else that is safe for you fits the limits you gave either. Would you like to … / No dessert under ₹150 fits your veg diet and tree‑nut allergy. The cheapest safe dessert we can offer is ₹184. Do you want to relax the budget to ₹200, or would you like me to pick a different dish? |
