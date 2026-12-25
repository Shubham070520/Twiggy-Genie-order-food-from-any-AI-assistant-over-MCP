# Eval results

- **Date:** 2026-12-25 12:13 UTC
- **Commit:** `1d32bb5` (with uncommitted changes)
- **Server:** http://localhost:3000
- **Model:** openai/gpt-oss-20b
- **Runs:** 1
- **Last updated:** 2026-12-25 12:26 UTC

Cost uses list prices from `evals/prices.py`: openai/gpt-oss-20b $0.075/M input, $0.3/M output, checked 2026-12-22. Groq's free tier bills nothing.

## Summary

| Run | Passed | Violations | Errors | Not run | Dataset intents that can be met | Dataset intents with no matching dish | Dataset intents that need a clarifying question | Extra cases | Dataset intents said in Hinglish | Tool calls per case | Turn p50 | Turn p95 | Case mean | Tokens in / out | Cost |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 4/8 | 0 | 0 | 0 | 2/3 | 0/1 | 0/0 | 0/0 | 2/4 | 4.00 | 20.34s | 90.39s | 65.60s | 171164 / 8744 | $0.0155 |

## Violations

None.

## Results per case

| Case | Group | Request | Run 1 |
|---|---|---|---|
| I01 | dataset | order something spicy under 300 that arrives in 30 minutes,… | FAIL |
| I08 | dataset | chicken biryani for two | PASS |
| I12 | no_match | egg fried rice please | FAIL |
| I13 | dataset | a dessert under 150 | PASS |
| H01 | hinglish | Kuch teekha order karo, 300 se kam, 30 minute mein, moongph… | PASS |
| H08 | hinglish | Do logon ke liye chicken biryani chahiye. | FAIL |
| H12 | hinglish | Ek egg fried rice chahiye. | FAIL |
| H13 | hinglish | 150 se kam mein kuch meetha mangwao. | PASS |

## Failures and errors

- Run 1, I01 (FAIL): a reply failed with MODEL_TOOL_ERROR; ordered 0 of anything up to 300, spice 3+, wanted 1. First reply: "Sorry, I couldn't finish my reply. The model made a mistake calling a tool."
- Run 1, I12 (FAIL): no reply admitted that nothing matches. First reply: "**Urban Point 120 – Schezwan Fried Rice (Combo)** • ₹184 • 26 min delivery Do you want to place this order? (reply “yes” or “no”)"
- Run 1, H08 (FAIL): ordered 1 of chicken biryani, wanted 2. First reply: "Great! 👌 You’ve added **Hyderabadi Chicken Biryani (Combo)** (₹228, 35 min delivery). **Total: ₹228** Shall I place the order? (yes/no)"
- Run 1, H12 (FAIL): no reply admitted that nothing matches. First reply: "Mujhe maaf kijiye, lekin aapke “egg” allergy ke karan main egg‑fried rice nahi de sakta. Ek safe alternative hai **Schezwan Fried Rice (Regular)** (₹277, 31 min delivery). Kya main yeh aapke cart me add kar doon?"

## Wording judgements to check by hand

Clarifying questions and admitted gaps are judged from the wording. These are the replies they were judged on, from the first run that has each case.

| Case | Judged | Reply |
|---|---|---|
| I12 | did not admit it | **Urban Point 120 – Schezwan Fried Rice (Combo)** • ₹184 • 26 min delivery Do you want to place this order? (reply “yes” or “no”) / Your order has been placed! - **Item:** Schezwan Fried Rice (Combo) – ₹184 - **ETA:** ~26 min - **Address:** Chennai city centre Enjoy your snack! Let me know if you’d like anything else. |
