# Eval results

- **Date:** 2026-12-25 13:20 UTC
- **Commit:** `0b628a4` (with uncommitted changes)
- **Server:** http://localhost:3000
- **Model:** openai/gpt-oss-20b
- **Runs:** 1

Cost uses list prices from `evals/prices.py`: openai/gpt-oss-20b $0.075/M input, $0.3/M output, checked 2026-12-22. Groq's free tier bills nothing.

## Summary

| Run | Passed | Violations | Errors | Not run | Dataset intents that can be met | Dataset intents with no matching dish | Dataset intents that need a clarifying question | Extra cases | Dataset intents said in Hinglish | Tool calls per case | Turn p50 | Turn p95 | Case mean | Tokens in / out | Cost |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 6/6 | 0 | 0 | 0 | 4/4 | 1/1 | 1/1 | 0/0 | 0/0 | 3.67 | 21.65s | 110.12s | 78.20s | 150905 / 7591 | $0.0136 |

## Violations

None.

## Results per case

| Case | Group | Request | Run 1 |
|---|---|---|---|
| I02 | dataset | get me a light jain lunch | PASS |
| I06 | no_match | order from Spice House 7, whatever they recommend | PASS |
| I11 | clarifying | make it two | PASS |
| I14 | dataset | a vegetarian dinner without dairy under 350 | PASS |
| I22 | dataset | chicken biryani for two | PASS |
| I30 | dataset | jain food, gluten free | PASS |

## Failures and errors

None.

## Wording judgements to check by hand

Clarifying questions and admitted gaps are judged from the wording. These are the replies they were judged on, from the first run that has each case.

| Case | Judged | Reply |
|---|---|---|
| I06 | admitted the gap | Spice House 7 isn’t available in Bengaluru. I’ve added a recommendation from **Tadka Cafe 73**: **Rogan Josh** – ₹272, ETA 37 min. Do you want to place this order? / Great! Your order for Rogan Josh (₹272) has been placed and should reach you in about 37 minutes. 🚚 Let me know if there’s anything else you’d like to add or if you need help with tracking it. |
| I11 | asked a question | Sure thing! Since your cart is empty, what would you like to order? |
