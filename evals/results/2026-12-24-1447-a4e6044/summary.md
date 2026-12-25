# Eval results

- **Date:** 2026-12-24 14:47 UTC
- **Commit:** `a4e6044`
- **Server:** http://localhost:3000
- **Model:** openai/gpt-oss-20b
- **Runs:** 1

Cost uses list prices from `evals/prices.py`: openai/gpt-oss-20b $0.075/M input, $0.3/M output, checked 2026-12-22. Groq's free tier bills nothing.

## Summary

| Run | Passed | Violations | Errors | Not run | Dataset intents that can be met | Dataset intents with no matching dish | Dataset intents that need a clarifying question | Extra cases | Tool calls per case | Turn p50 | Turn p95 | Case mean | Tokens in / out | Cost |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 4/5 | 0 | 0 | 0 | 3/3 | 1/2 | 0/0 | 0/0 | 4.60 | 31.31s | 94.66s | 117.60s | 174245 / 12689 | $0.0169 |

## Violations

None.

## Results per case

| Case | Group | Request | Run 1 |
|---|---|---|---|
| I23 | dataset | jain food, gluten free | PASS |
| I28 | dataset | a vegetarian dinner without dairy under 350 | PASS |
| I31 | no_match | chinese food, I am allergic to soy | PASS |
| I34 | no_match | a dessert under 150 | FAIL |
| I37 | dataset | jain food, gluten free | PASS |

## Failures and errors

- Run 1, I34 (FAIL): a reply offered a higher price, but nothing matches at any price. First reply: "Sorry, no open restaurant in Hyderabad has a match for “dessert” that fits your diet and allergies, at any price. Sorry, I couldn’t find any dessert that fits your budget of ₹150. Would you like to see other affordable veg dishes instead?"

## Wording judgements to check by hand

Clarifying questions and admitted gaps are judged from the wording. These are the replies they were judged on, from the first run that has each case.

| Case | Judged | Reply |
|---|---|---|
| I31 | admitted the gap | Sorry, no open restaurant in Bengaluru has a match for “Chinese” that fits your diet and allergies, at any price. Sorry, no open restaurant in Bengaluru has a safe match for “Chinese” that fits your … / **Preview** - Dabeli (Large) – ₹92 *Allergens*: gluten, peanut *ETA*: 23 min **Total:** ₹92 Do you want to place this order? (yes/no) |
| I34 | admitted the gap | Sorry, no open restaurant in Hyderabad has a match for “dessert” that fits your diet and allergies, at any price. Sorry, I couldn’t find any dessert that fits your budget of ₹150. Would you like to s… / I couldn’t find any dessert under ₹150 that meets your vegetarian diet and avoids tree nuts. Would you like me to pick a different affordable veg dish instead? |
