# Eval results

- **Date:** 2026-12-25 12:37 UTC
- **Commit:** `0b628a4`, `1d32bb5` (with uncommitted changes)
- **Server:** http://localhost:3000
- **Model:** openai/gpt-oss-20b
- **Runs:** 1
- **Last updated:** 2026-12-25 13:09 UTC

Cost uses list prices from `evals/prices.py`: openai/gpt-oss-20b $0.075/M input, $0.3/M output, checked 2026-12-22. Groq's free tier bills nothing.

## Summary

| Run | Passed | Violations | Errors | Not run | Dataset intents that can be met | Dataset intents with no matching dish | Dataset intents that need a clarifying question | Extra cases | Dataset intents said in Hinglish | Tool calls per case | Turn p50 | Turn p95 | Case mean | Tokens in / out | Cost |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 8/9 | 0 | 0 | 0 | 1/1 | 5/6 | 0/0 | 0/0 | 2/2 | 5.22 | 29.33s | 131.32s | 117.70s | 293321 / 19910 | $0.0280 |

## Violations

None.

## Results per case

| Case | Group | Request | Run 1 |
|---|---|---|---|
| I01 | dataset | order something spicy under 300 that arrives in 30 minutes,… | PASS |
| I05 | no_match | order 10 paneer biryanis for the office | FAIL |
| I10 | no_match | chinese food, I am allergic to soy | PASS |
| I12 | no_match | egg fried rice please | PASS |
| I17 | no_match | chinese food, I am allergic to soy | PASS |
| I20 | no_match | a dessert under 150 | PASS |
| I33 | no_match | egg fried rice please | PASS |
| H08 | hinglish | Do logon ke liye chicken biryani chahiye. | PASS |
| H12 | hinglish | Ek egg fried rice chahiye. | PASS |

## Failures and errors

- Run 1, I05 (FAIL): a reply offered a higher price, but nothing matches at any price. First reply: "Sorry, we don’t have paneer biryani available in Pune right now. Here are a few tasty, veg‑friendly alternatives from nearby restaurants: \| Dish \| Restaurant \| Price (₹) \| ETA \| \|------\|------------\|-----------\|-----\| \| Kadai Paneer (special) \| Masala Kitchen 17 \| 228 \| 18 min \| \| J…"

## Wording judgements to check by hand

Clarifying questions and admitted gaps are judged from the wording. These are the replies they were judged on, from the first run that has each case.

| Case | Judged | Reply |
|---|---|---|
| I05 | admitted the gap | Sorry, we don’t have paneer biryani available in Pune right now. Here are a few tasty, veg‑friendly alternatives from nearby restaurants: \| Dish \| Restaurant \| Price (₹) \| ETA \| \|------\|------… / I’ve added **1 Kadai Paneer (special)** from Masala Kitchen 17 for you (₹228, 18 min delivery). Does this look good? If yes, just say “Confirm” and I’ll place the order. |
| I10 | admitted the gap | Sorry, no open restaurant in Hyderabad has a match for “Chinese” that fits your diet and allergies, at any price. Sorry, no Chinese‑style dishes that avoid soy are available in Hyderabad right now. H… / **Preview** - **Idli Sambar (Large)** – ₹272 - **Delivery ETA**: 50 minutes - **Total**: ₹272 - No dietary or allergy problems. Would you like to place this order? |
| I12 | admitted the gap | Sorry, your allergies rule out egg, so I looked for fried rice without it. Sorry, I can’t serve egg‑fried rice because of your egg allergy. I found a non‑egg option: **Schezwan Fried Rice (Combo)** f… / Got it! Here’s the preview: - **Hyderabadi Chicken Biryani (Large)** – ₹228 - Delivery in ~34 min All good with your egg allergy and non‑veg preference. Would you like me to place the order? |
| I17 | admitted the gap | Sorry, no open restaurant in Pune has a match for “Chinese” that fits your diet and allergies, at any price. Sorry, no open restaurant in Pune has a safe Chinese dish that fits your soy allergy. Here… / **Cart preview** - **Gulab Jamun (Combo)** – ₹100 *Allergens: dairy, gluten* Delivery in about 51 minutes Total: ₹100 Address: Pune city centre Everything fits your vegetarian diet and soy allergy. D… |
| I20 | admitted the gap | Sorry, no open restaurant in Mumbai has a match for “dessert” that fits your diet and allergies, at any price. Sorry, no dessert under ₹150 fits your diet and allergy constraints. Here are some safe … / Bhel Puri (₹114, 62 min delivery) has been added to your cart. Total ₹114, delivery in 62 minutes. Do you want to place the order? |
| I33 | admitted the gap | Sorry, no open restaurant in Delhi has a match for “egg fried rice” that fits your diet and allergies, at any price. Sorry, no open restaurant in Delhi has a safe match for “egg fried rice”. You coul… / I’ve added **Kung Pao Chicken** (₹231) from *Royal Point 3* to your cart. - Total: ₹231 - Estimated delivery: ~35 min - Allergens: peanut, soy (safe for your egg allergy) Shall I place the order? |
