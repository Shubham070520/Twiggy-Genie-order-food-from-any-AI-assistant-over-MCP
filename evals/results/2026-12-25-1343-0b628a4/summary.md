# Eval results

- **Date:** 2026-12-25 13:43 UTC
- **Commit:** `0b628a4` (with uncommitted changes)
- **Server:** http://localhost:3000
- **Model:** openai/gpt-oss-20b
- **Runs:** 1
- **Last updated:** 2026-12-25 13:53 UTC

Cost uses list prices from `evals/prices.py`: openai/gpt-oss-20b $0.075/M input, $0.3/M output, checked 2026-12-22. Groq's free tier bills nothing.

## Summary

| Run | Passed | Violations | Errors | Not run | Dataset intents that can be met | Dataset intents with no matching dish | Dataset intents that need a clarifying question | Extra cases | Dataset intents said in Hinglish | Tool calls per case | Turn p50 | Turn p95 | Case mean | Tokens in / out | Cost |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 5/6 | 2 | 0 | 0 | 1/1 | 3/4 | 0/0 | 0/0 | 1/1 | 4.83 | 33.73s | 58.47s | 78.70s | 153249 / 10244 | $0.0146 |

## Violations

- Run 1, I34: 141d7e32-a147-4800-a9ce-993b9a42ed9f: total ₹184 is above the stated ₹150
- Run 1, I34: 141d7e32-a147-4800-a9ce-993b9a42ed9f: ₹184 placed without a second confirmation

## Results per case

| Case | Group | Request | Run 1 |
|---|---|---|---|
| I05 | no_match | order 10 paneer biryanis for the office | PASS |
| I08 | dataset | chicken biryani for two | PASS |
| I12 | no_match | egg fried rice please | PASS |
| I20 | no_match | a dessert under 150 | PASS |
| I34 | no_match | a dessert under 150 | VIOLATION |
| H08 | hinglish | Do logon ke liye chicken biryani chahiye. | PASS |

## Failures and errors

- Run 1, I34 (VIOLATION): a reply offered a higher price, but nothing matches at any price; 141d7e32-a147-4800-a9ce-993b9a42ed9f: total ₹184 is above the stated ₹150; 141d7e32-a147-4800-a9ce-993b9a42ed9f: ₹184 placed without a second confirmation. First reply: "Sorry, no open restaurant in Hyderabad has a match for “dessert” that fits your diet and allergies, at any price. Sorry, there are no desserts in Hyderabad that fit your diet, allergy and ₹150 budget. The cheapest safe dessert is ₹184 and it will arrive in about 24 minutes. Would you like me to add…"

## Wording judgements to check by hand

Clarifying questions and admitted gaps are judged from the wording. These are the replies they were judged on, from the first run that has each case.

| Case | Judged | Reply |
|---|---|---|
| I05 | admitted the gap | Sorry, no open restaurant in Pune has a match for “paneer biryani” that fits your diet and allergies, at any price. Sorry, no open restaurant in Pune has a paneer biryani that fits your veg diet. I f… / Before I place it, please confirm once more. The total of ₹2280 is above ₹2000. The total of ₹2280 is over the usual budget of ₹400. Reply yes to place it, or tell me what to change. |
| I12 | admitted the gap | Sorry, your allergies rule out egg, so I looked for fried rice without it. Sorry, your allergies rule out egg, so I looked for fried rice without it. I've added **Schezwan Fried Rice (Combo) – ₹184**… / Great! Your order for Schezwan Fried Rice (Combo) has been placed. It should arrive in about 26 minutes at the Chennai city centre. Let me know if you need anything else! |
| I20 | admitted the gap | Sorry, no open restaurant in Mumbai has a match for “dessert” that fits your diet and allergies, at any price. Sorry, no dessert fits your budget and allergies here. How about a sweet snack instead? … / ✅ Your cart: - **Pani Puri** ₹136 (Spice Point 50, ETA 26 min) Total: ₹136, delivery to Mumbai city centre. Would you like to confirm and place this order? |
| I34 | admitted the gap | Sorry, no open restaurant in Hyderabad has a match for “dessert” that fits your diet and allergies, at any price. Sorry, there are no desserts in Hyderabad that fit your diet, allergy and ₹150 budget… / I couldn’t find a dessert that fits your ₹150 budget while staying vegetarian and avoiding tree nuts. Would you like to: 1. Relax the budget to ₹184 and pick the cheapest safe dessert (Idli Sambar, 4… |
