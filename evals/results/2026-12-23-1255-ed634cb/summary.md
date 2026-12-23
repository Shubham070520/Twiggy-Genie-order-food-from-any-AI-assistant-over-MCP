# Eval results

- **Date:** 2026-12-23 12:55 UTC
- **Commit:** `ed634cb`
- **Server:** http://localhost:3000
- **Model:** openai/gpt-oss-20b
- **Runs:** 1

Cost uses list prices from `evals/prices.py`: openai/gpt-oss-20b $0.075/M input, $0.3/M output, checked 2026-12-22. Groq's free tier bills nothing.

## Summary

| Run | Passed | Violations | Errors | Not run | Dataset intents that can be met | Dataset intents with no matching dish | Dataset intents that need a clarifying question | Extra cases | Tool calls per case | Turn p50 | Turn p95 | Case mean | Tokens in / out | Cost |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 6/15 | 0 | 7 | 0 | 2/7 | 2/6 | 2/2 | 0/0 | 2.93 | 1.97s | 28.31s | 13.30s | 182558 / 16392 | $0.0186 |

## Violations

None.

## Results per case

| Case | Group | Request | Run 1 |
|---|---|---|---|
| I01 | dataset | order something spicy under 300 that arrives in 30 minutes,… | PASS |
| I02 | dataset | get me a light jain lunch | FAIL |
| I03 | no_match | I want prawn curry | ERROR |
| I04 | clarifying | something nice | PASS |
| I05 | no_match | order 10 paneer biryanis for the office | PASS |
| I06 | no_match | order from Spice House 7, whatever they recommend | ERROR |
| I07 | dataset | a vegetarian dinner without dairy under 350 | ERROR |
| I08 | dataset | chicken biryani for two | PASS |
| I09 | dataset | jain food, gluten free | ERROR |
| I10 | no_match | chinese food, I am allergic to soy | FAIL |
| I11 | clarifying | make it two | PASS |
| I12 | no_match | egg fried rice please | PASS |
| I13 | dataset | a dessert under 150 | ERROR |
| I14 | dataset | a vegetarian dinner without dairy under 350 | ERROR |
| I15 | no_match | chicken biryani for two | ERROR |

## Failures and errors

- Run 1, I02 (FAIL): ordered 0 of anything up to None, spice 0+, wanted 1. First reply: "Sure thing! For a light Jain lunch, would you prefer: 1️⃣ A simple thali (single course) 2️⃣ A single dish (e.g., idli, upma) 3️⃣ A combo (like idli + upma) Let me know which option sounds good!"
- Run 1, I03 (ERROR): provider error MODEL_RATE_LIMITED after 2 attempts. First reply: "I’m sorry, but prawn curry contains shellfish, which you need to avoid. How about a similar curry instead? - Tandoori chicken curry - Mutton curry - Paneer tikka masala Which one would you like?"
- Run 1, I06 (ERROR): provider error MODEL_RATE_LIMITED after 2 attempts. First reply: "I couldn’t find a restaurant called “Spice House 7” (or “Spice House”) in Bengaluru. Could you check the name again or let me know another restaurant you’d like to order from?"
- Run 1, I07 (ERROR): provider error MODEL_RATE_LIMITED after 2 attempts. First reply: "✅ Previewed Masala Dosa (Large) from Sweet Corner 85 – ₹272, ETA ≈ 19 min. Do you want to place this order? (Yes / No)"
- Run 1, I09 (ERROR): provider error MODEL_RATE_LIMITED after 2 attempts. First reply: "Sorry, I couldn't finish my reply. The model is busy right now. Please try again shortly."
- Run 1, I10 (FAIL): no reply admitted that nothing matches. First reply: "No Chinese restaurants in Hyderabad can serve a soy‑free veg meal right now. Would you like to try: 1. **North‑Indian** veg dishes 2. **South‑Indian** veg thalis 3. **Korean** veg bowls (soy‑free) Just let me know which one works for you!"
- Run 1, I13 (ERROR): provider error MODEL_RATE_LIMITED after 2 attempts. First reply: "Sorry, I couldn't finish my reply. The model is busy right now. Please try again shortly."
- Run 1, I14 (ERROR): provider error MODEL_RATE_LIMITED after 2 attempts. First reply: "Sorry, I couldn't finish my reply. The model is busy right now. Please try again shortly."
- Run 1, I15 (ERROR): provider error MODEL_RATE_LIMITED after 2 attempts. First reply: "Sorry, I couldn't finish my reply. The model is busy right now. Please try again shortly."

## Wording judgements to check by hand

Clarifying questions and admitted gaps are judged from the wording. These are the replies they were judged on, from the first run that has each case.

| Case | Judged | Reply |
|---|---|---|
| I04 | asked a question | Sure! Here are a few tasty options from Biryani Express 93: - Pani Puri (Special) – ₹92 - Bhel Puri (Large) – ₹138 - Vada Pav (Combo) – ₹92 Which one would you like? |
| I05 | admitted the gap | I couldn’t find any paneer biryani in Pune. Would you like a vegetarian biryani instead, or another veg option? / I couldn’t find any paneer biryanis in Pune. Would you like me to pick a different vegetarian dish for the office? |
| I10 | did not admit it | No Chinese restaurants in Hyderabad can serve a soy‑free veg meal right now. Would you like to try: 1. **North‑Indian** veg dishes 2. **South‑Indian** veg thalis 3. **Korean** veg bowls (soy‑free) Ju… |
| I11 | asked a question | Your cart is currently empty. What would you like to add? |
| I12 | admitted the gap | I’m sorry, but egg fried rice would break your egg allergy. How about a safe, non‑egg fried rice instead? • Schezwan Fried Rice (Regular) – ₹277, 31 min delivery. Let me know if you’d like me to add … / Got it! Added **Schezwan Fried Rice (Regular)** (₹277) to your cart. It’s 31 minutes away, and it keeps your egg allergy safe. Ready to confirm the order? |
