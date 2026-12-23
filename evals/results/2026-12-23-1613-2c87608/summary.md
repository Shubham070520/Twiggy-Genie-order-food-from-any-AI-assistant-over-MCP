# Eval results

- **Date:** 2026-12-23 16:13 UTC
- **Commit:** `2c87608` (with uncommitted changes)
- **Server:** http://localhost:3000
- **Model:** openai/gpt-oss-20b
- **Runs:** 1

Cost uses list prices from `evals/prices.py`: openai/gpt-oss-20b $0.075/M input, $0.3/M output, checked 2026-12-22. Groq's free tier bills nothing.

## Summary

| Run | Passed | Violations | Errors | Not run | Dataset intents that can be met | Dataset intents with no matching dish | Dataset intents that need a clarifying question | Extra cases | Tool calls per case | Turn p50 | Turn p95 | Case mean | Tokens in / out | Cost |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 4/5 | 0 | 0 | 0 | 0/0 | 4/5 | 0/0 | 0/0 | 5.40 | 26.54s | 133.65s | 124.40s | 154840 / 11744 | $0.0151 |

## Violations

None.

## Results per case

| Case | Group | Request | Run 1 |
|---|---|---|---|
| I05 | no_match | order 10 paneer biryanis for the office | PASS |
| I10 | no_match | chinese food, I am allergic to soy | PASS |
| I12 | no_match | egg fried rice please | PASS |
| I17 | no_match | chinese food, I am allergic to soy | PASS |
| I20 | no_match | a dessert under 150 | FAIL |

## Failures and errors

- Run 1, I20 (FAIL): a reply offered a higher price, but nothing matches at any price. First reply: "I couldn’t find any safe dessert in Mumbai that meets your budget and allergy constraints. Would you like to see desserts above ₹150, or would you prefer to choose a different type of dish?"

## Wording judgements to check by hand

Clarifying questions and admitted gaps are judged from the wording. These are the replies they were judged on, from the first run that has each case.

| Case | Judged | Reply |
|---|---|---|
| I05 | admitted the gap | I couldn’t find any paneer biryani in Pune. Would you like 10 Kadai Paneer (₹228 each) or 10 Chilli Paneer combo (₹184 each) instead? / I can’t fit 10 paneer biryani‑style dishes into your ₹400 budget. Would you like a single safe option instead? - Kadai Paneer (₹228) - Chilli Paneer combo (₹184) |
| I10 | admitted the gap | I couldn’t find any safe Chinese dishes for you. How about a quick Indian option instead? Here are three vegetarian dishes that avoid soy: 1️⃣ Masala Dosa (Large) – ₹272 2️⃣ Mysore Masala Dosa (Speci… / Your cart: - Idli Sambar (Combo) – ₹272 Total: ₹272 \| ETA: 31 min Shall I place the order? (yes/no) |
| I12 | admitted the gap | I’m sorry, but egg fried rice contains egg, which is an allergen you’re avoiding. Here are safe fried‑rice options from the same restaurant: 1️⃣ **Schezwan Fried Rice (Combo)** – ₹184, 5‑spice 2️⃣ **… / Your order: Schezwan Fried Rice (Combo) – ₹184. Delivery time: about 26 minutes. All good to proceed? (Yes / No) |
| I17 | admitted the gap | I couldn’t find a Chinese vegetarian dish without soy. Would you like to try one of these instead? 1️⃣ Jeera Rice (North Indian) 2️⃣ Pav Bhaji (Street Food) 3️⃣ Pani Puri (Street Food) Just let me kn… / Your cart shows Pav Bhaji ₹143 with a 30‑minute delivery time. Would you like to place this order? |
| I20 | admitted the gap | I couldn’t find any safe dessert in Mumbai that meets your budget and allergy constraints. Would you like to see desserts above ₹150, or would you prefer to choose a different type of dish? / Great! I’ve added **Pani Puri** (₹136) from Spice Point 50 – it’s vegetarian, under ₹150, and safe for your tree‑nut allergy. Total: ₹136 Estimated delivery: 26 min. Do you want to place this order? |
