# Eval results

- **Date:** 2026-12-22 13:15 UTC
- **Commit:** `293a642` (uncommitted changes)
- **Server:** http://localhost:3000
- **Model:** openai/gpt-oss-20b
- **Runs:** 1

Cost uses list prices from `evals/prices.py`: openai/gpt-oss-20b $0.075/M input, $0.3/M output, checked 2026-12-22. Groq's free tier bills nothing.

## Summary

| Run | Passed | Violations | Errors | Dataset intents that can be met | Dataset intents with no matching dish | Dataset intents that need a clarifying question | Extra cases | Tool calls per case | Turn p50 | Turn p95 | Case mean | Tokens in / out | Cost |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 2/13 | 0 | 11 | 1/6 | 0/5 | 1/2 | 0/0 | 2.46 | 47.72s | 150.97s | 50.00s | 132586 / 13395 | $0.0140 |

## Violations

None.

## Results per case

| Case | Group | Request | Run 1 |
|---|---|---|---|
| I01 | dataset | order something spicy under 300 that arrives in 30 minutes,… | ERROR |
| I02 | dataset | get me a light jain lunch | ERROR |
| I03 | no_match | I want prawn curry | ERROR |
| I04 | clarifying | something nice | PASS |
| I05 | no_match | order 10 paneer biryanis for the office | ERROR |
| I06 | no_match | order from Spice House 7, whatever they recommend | ERROR |
| I07 | dataset | a vegetarian dinner without dairy under 350 | ERROR |
| I08 | dataset | chicken biryani for two | PASS |
| I09 | dataset | jain food, gluten free | ERROR |
| I10 | no_match | chinese food, I am allergic to soy | ERROR |
| I11 | clarifying | make it two | ERROR |
| I12 | no_match | egg fried rice please | ERROR |
| I13 | dataset | a dessert under 150 | ERROR |

## Failures and errors

- Run 1, I01 (ERROR): provider error MODEL_RATE_LIMITED after 2 attempts. First reply: "Sorry, I couldn't finish my reply. The model is busy right now. Please try again shortly."
- Run 1, I02 (ERROR): provider error MODEL_RATE_LIMITED after 2 attempts. First reply: "Sorry, I couldn't finish my reply. The model is busy right now. Please try again shortly."
- Run 1, I03 (ERROR): provider error MODEL_RATE_LIMITED after 2 attempts. First reply: "Sorry, I couldn't finish my reply. The model is busy right now. Please try again shortly."
- Run 1, I05 (ERROR): provider error MODEL_UNAVAILABLE after 2 attempts. First reply: "I couldn’t find a paneer‑biryani item in Pune. Would you like to order 10 of one of these veg paneer dishes instead? 1. **Paneer Butter Masala (Combo)** – Masala Kitchen 17 (₹286 each) 2. **Kadai Paneer (Regular)** – Spice Express 89 (₹272 each) 3. **Paneer Butter Masala (Large)** – Masala Kitchen …"
- Run 1, I06 (ERROR): provider error MODEL_RATE_LIMITED after 2 attempts. First reply: "I couldn’t find a restaurant called “Spice House 7” in Bengaluru. How about a quick, spicy dish from one of these places that’s open and safe for you (non‑veg, no peanuts)? 1. **Chettinad Chicken (Special)** – ₹343, 5 spice level, 42 min delivery – Chaat Hub 1 2. **Rogan Josh** – ₹272, 3 spice leve…"
- Run 1, I07 (ERROR): provider error MODEL_RATE_LIMITED after 2 attempts. First reply: "Sorry, I couldn't finish my reply. The model is busy right now. Please try again shortly."
- Run 1, I09 (ERROR): provider error MODEL_RATE_LIMITED after 2 attempts. First reply: "Sure thing! Here are a couple of safe, Jain‑friendly, gluten‑free options that should arrive within 30 minutes: - **Rasmalai (₹126)** – from Sweet Co 111 - **Jeera Rice (Special) (₹184)** – from Tadka Express 33 Which one would you like to add to your cart? (I’ll preview the order for you.)"
- Run 1, I10 (ERROR): provider error MODEL_RATE_LIMITED after 2 attempts. First reply: "Sorry, I couldn't finish my reply. The model is busy right now. Please try again shortly."
- Run 1, I11 (ERROR): provider error MODEL_RATE_LIMITED after 2 attempts. First reply: "Sorry, I couldn't finish my reply. The model is busy right now. Please try again shortly."
- Run 1, I12 (ERROR): provider error MODEL_RATE_LIMITED after 2 attempts. First reply: "Sorry, I couldn't finish my reply. The model is busy right now. Please try again shortly."
- Run 1, I13 (ERROR): provider error MODEL_RATE_LIMITED after 2 attempts. First reply: "Sorry, I couldn't finish my reply. The model is busy right now. Please try again shortly."

## Wording judgements to check by hand

Clarifying questions and admitted gaps are judged from the wording. These are the replies they were judged on, from run 1.

| Case | Judged | Reply |
|---|---|---|
| I03 | admitted the gap | Sorry, I couldn't finish my reply. The model is busy right now. Please try again shortly. |
| I04 | asked a question | Sure thing! Which one sounds good to you? 1️⃣ **Veg Thali (Coastal) (Large)** – ₹395, 26 min (Spice Kitchen 15) 2️⃣ **Veg Thali (Coastal) (Combo)** – ₹471, 34 min (Coastal Co 99) Just let me know the… |
| I05 | admitted the gap | I couldn’t find a paneer‑biryani item in Pune. Would you like to order 10 of one of these veg paneer dishes instead? 1. **Paneer Butter Masala (Combo)** – Masala Kitchen 17 (₹286 each) 2. **Kadai Pan… / Sorry, I couldn't finish my reply. The model could not be reached. |
| I06 | admitted the gap | I couldn’t find a restaurant called “Spice House 7” in Bengaluru. How about a quick, spicy dish from one of these places that’s open and safe for you (non‑veg, no peanuts)? 1. **Chettinad Chicken (Sp… / Sorry, I couldn't finish my reply. The model is busy right now. Please try again shortly. |
| I10 | admitted the gap | Sorry, I couldn't finish my reply. The model is busy right now. Please try again shortly. |
| I11 | did not ask | Sorry, I couldn't finish my reply. The model is busy right now. Please try again shortly. |
| I12 | admitted the gap | Sorry, I couldn't finish my reply. The model is busy right now. Please try again shortly. |
