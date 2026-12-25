# Eval results

- **Date:** 2026-12-25 12:37 UTC
- **Commit:** `1d32bb5` (with uncommitted changes)
- **Server:** http://localhost:3000
- **Model:** openai/gpt-oss-20b
- **Runs:** 1
- **Last updated:** 2026-12-25 12:46 UTC

Cost uses list prices from `evals/prices.py`: openai/gpt-oss-20b $0.075/M input, $0.3/M output, checked 2026-12-22. Groq's free tier bills nothing.

## Summary

| Run | Passed | Violations | Errors | Not run | Dataset intents that can be met | Dataset intents with no matching dish | Dataset intents that need a clarifying question | Extra cases | Dataset intents said in Hinglish | Tool calls per case | Turn p50 | Turn p95 | Case mean | Tokens in / out | Cost |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 4/6 | 0 | 1 | 0 | 1/1 | 1/3 | 0/0 | 0/0 | 2/2 | 4.50 | 21.79s | 131.32s | 78.00s | 157564 / 12462 | $0.0156 |

## Violations

None.

## Results per case

| Case | Group | Request | Run 1 |
|---|---|---|---|
| I01 | dataset | order something spicy under 300 that arrives in 30 minutes,… | PASS |
| I05 | no_match | order 10 paneer biryanis for the office | FAIL |
| I10 | no_match | chinese food, I am allergic to soy | ERROR |
| I12 | no_match | egg fried rice please | PASS |
| H08 | hinglish | Do logon ke liye chicken biryani chahiye. | PASS |
| H12 | hinglish | Ek egg fried rice chahiye. | PASS |

## Failures and errors

- Run 1, I05 (FAIL): a reply offered a higher price, but nothing matches at any price. First reply: "Sorry, we don’t have paneer biryani available in Pune right now. Here are a few tasty, veg‑friendly alternatives from nearby restaurants: \| Dish \| Restaurant \| Price (₹) \| ETA \| \|------\|------------\|-----------\|-----\| \| Kadai Paneer (special) \| Masala Kitchen 17 \| 228 \| 18 min \| \| J…"
- Run 1, I10 (ERROR): provider error MODEL_RATE_LIMITED after 3 attempts. First reply: "Sorry, I couldn't finish my reply. The model is busy right now. Please try again shortly."

## Wording judgements to check by hand

Clarifying questions and admitted gaps are judged from the wording. These are the replies they were judged on, from the first run that has each case.

| Case | Judged | Reply |
|---|---|---|
| I05 | admitted the gap | Sorry, we don’t have paneer biryani available in Pune right now. Here are a few tasty, veg‑friendly alternatives from nearby restaurants: \| Dish \| Restaurant \| Price (₹) \| ETA \| \|------\|------… / I’ve added **1 Kadai Paneer (special)** from Masala Kitchen 17 for you (₹228, 18 min delivery). Does this look good? If yes, just say “Confirm” and I’ll place the order. |
| I12 | admitted the gap | Sorry, your allergies rule out egg, so I looked for fried rice without it. Sorry, I can’t serve egg‑fried rice because of your egg allergy. I found a non‑egg option: **Schezwan Fried Rice (Combo)** f… / Got it! Here’s the preview: - **Hyderabadi Chicken Biryani (Large)** – ₹228 - Delivery in ~34 min All good with your egg allergy and non‑veg preference. Would you like me to place the order? |
