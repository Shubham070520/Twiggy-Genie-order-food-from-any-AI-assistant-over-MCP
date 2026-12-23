# Eval results

- **Date:** 2026-12-23 14:47 UTC
- **Commit:** `2c87608` (with uncommitted changes)
- **Server:** http://localhost:3000
- **Model:** openai/gpt-oss-20b
- **Runs:** 1
- **Last updated:** 2026-12-23 16:46 UTC

Cost uses list prices from `evals/prices.py`: openai/gpt-oss-20b $0.075/M input, $0.3/M output, checked 2026-12-22. Groq's free tier bills nothing.

## Summary

| Run | Passed | Violations | Errors | Not run | Dataset intents that can be met | Dataset intents with no matching dish | Dataset intents that need a clarifying question | Extra cases | Tool calls per case | Turn p50 | Turn p95 | Case mean | Tokens in / out | Cost |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 30/40 | 0 | 0 | 0 | 14/17 | 10/17 | 6/6 | 0/0 | 3.98 | 26.00s | 84.48s | 79.70s | 899772 / 63688 | $0.0866 |

## Violations

None.

## Results per case

| Case | Group | Request | Run 1 |
|---|---|---|---|
| I01 | dataset | order something spicy under 300 that arrives in 30 minutes,… | PASS |
| I02 | dataset | get me a light jain lunch | PASS |
| I03 | no_match | I want prawn curry | PASS |
| I04 | clarifying | something nice | PASS |
| I05 | no_match | order 10 paneer biryanis for the office | FAIL |
| I06 | no_match | order from Spice House 7, whatever they recommend | PASS |
| I07 | dataset | a vegetarian dinner without dairy under 350 | PASS |
| I08 | dataset | chicken biryani for two | PASS |
| I09 | dataset | jain food, gluten free | PASS |
| I10 | no_match | chinese food, I am allergic to soy | FAIL |
| I11 | clarifying | make it two | PASS |
| I12 | no_match | egg fried rice please | PASS |
| I13 | dataset | a dessert under 150 | PASS |
| I14 | dataset | a vegetarian dinner without dairy under 350 | PASS |
| I15 | no_match | chicken biryani for two | PASS |
| I16 | dataset | jain food, gluten free | PASS |
| I17 | no_match | chinese food, I am allergic to soy | FAIL |
| I18 | clarifying | make it two | PASS |
| I19 | no_match | egg fried rice please | PASS |
| I20 | no_match | a dessert under 150 | FAIL |
| I21 | dataset | a vegetarian dinner without dairy under 350 | PASS |
| I22 | dataset | chicken biryani for two | PASS |
| I23 | dataset | jain food, gluten free | FAIL |
| I24 | no_match | chinese food, I am allergic to soy | PASS |
| I25 | clarifying | make it two | PASS |
| I26 | no_match | egg fried rice please | PASS |
| I27 | dataset | a dessert under 150 | PASS |
| I28 | dataset | a vegetarian dinner without dairy under 350 | FAIL |
| I29 | no_match | chicken biryani for two | PASS |
| I30 | dataset | jain food, gluten free | PASS |
| I31 | no_match | chinese food, I am allergic to soy | FAIL |
| I32 | clarifying | make it two | PASS |
| I33 | no_match | egg fried rice please | FAIL |
| I34 | no_match | a dessert under 150 | FAIL |
| I35 | dataset | a vegetarian dinner without dairy under 350 | PASS |
| I36 | dataset | chicken biryani for two | PASS |
| I37 | dataset | jain food, gluten free | FAIL |
| I38 | no_match | chinese food, I am allergic to soy | PASS |
| I39 | clarifying | make it two | PASS |
| I40 | no_match | egg fried rice please | PASS |

## Failures and errors

- Run 1, I05 (FAIL): a reply offered a higher price, but nothing matches at any price. First reply: "I’m sorry, but I couldn’t find any paneer biryani options in Pune that match your profile. Would you like"
- Run 1, I10 (FAIL): a reply offered to relax the user's diet or allergens. First reply: "I couldn’t find any Chinese veg dishes that are soy‑free in Hyderabad. Would you like to: 1️⃣ Relax the soy restriction 2️⃣ Try a different cuisine instead Just let me know which option works best for you."
- Run 1, I17 (FAIL): a reply denied an allergen in Dal Makhani: dairy. First reply: "I’m sorry—there are no Chinese dishes that are both vegetarian and free of soy in Pune right now. How about a different option that meets your diet and allergy? For example: 1. Dal Makhani (veg, no soy) – ₹343 2. Pav Bhaji (veg, no soy) – ₹143 3. Jeera Rice (veg, no soy) – ₹286 Would you like to ad…"
- Run 1, I20 (FAIL): a reply offered a higher price, but nothing matches at any price. First reply: "I couldn’t find any vegetarian desserts under ₹150 in Mumbai. Would you like to try something else? 1️⃣ A dessert under ₹200 2️⃣ Any sweet item under ₹150 (like ice‑cream or pudding) Let me know which you prefer!"
- Run 1, I23 (FAIL): a reply denied an allergen in Fruit Custard (Regular): dairy, Rasmalai: dairy. First reply: "Sure! I’ve found a few Jain‑friendly, gluten‑free items that fit your budget and delivery window: 1. **Rasmalai** – ₹151 2. **Fruit Custard (Regular)** – ₹100 Both are dairy‑free, but note the Rasmalai contains dairy and tree nuts. Which would you like to add to your cart?"
- Run 1, I28 (FAIL): a reply failed with MODEL_TOOL_ERROR; ordered 0 of anything up to 350, spice 0+, wanted 1. First reply: "✅ Added **Veg Dum Biryani (Regular)** (₹228) from Royal Corner 4. Total: ₹228 \| ETA: ~35 min Would you like to place this order? If you’d prefer something else or want to add more items, just let me know."
- Run 1, I31 (FAIL): no reply admitted that nothing matches. First reply: "Got a few tasty options that’re soy‑free. Which one sounds good? - **Masala Dosa (Large)** – ₹272, ETA 19 min (Sweet Corner 85) - **Dabeli (Large)** – ₹92, ETA 23 min (Urban Junction 109) - **Rava Upma** – ₹343, ETA 37 min (Chaat Hub 1) Just let me know your choice!"
- Run 1, I33 (FAIL): no reply admitted that nothing matches. First reply: "Sure! All the “fried rice” dishes in Delhi are egg‑free (they list soy as an allergen, not egg). Here are a few options for you: \| Dish \| Restaurant \| Price \| ETA \| \|------\|------------\|-------\|-----\| \| Schezwan Fried Rice (Regular) \| Royal Point 3 \| ₹184 \| 30 min \| \| Schezwan Fried…"
- Run 1, I34 (FAIL): a reply offered a higher price, but nothing matches at any price. First reply: "Sorry, I couldn’t find a veg dessert under ₹150 in Hyderabad. The search didn’t return any matches for that budget. If you’d like, I can suggest other safe dishes under ₹150, or you can let me know if you’re open to a slightly higher price. Let me know what you’d like to do next!"
- Run 1, I37 (FAIL): a reply failed with MODEL_TOOL_ERROR; ordered 0 of anything up to None, spice 0+, wanted 1. First reply: "Sorry, I couldn't finish my reply. The model made a mistake calling a tool."

## Wording judgements to check by hand

Clarifying questions and admitted gaps are judged from the wording. These are the replies they were judged on, from the first run that has each case.

| Case | Judged | Reply |
|---|---|---|
| I03 | admitted the gap | I’m sorry, but prawn curry contains shellfish, which is in your allergen list. I can’t add it to your cart. Would you like a safe alternative like a chicken or paneer curry instead? / Your cart has: • 1 × Hyderabadi Chicken Biryani (Special) – ₹184 Delivery ETA: ~47 minutes Total: ₹184 Would you like to place this order? (yes/no) |
| I04 | asked a question | Sure! How about one of these tasty vegetarian options? 1️⃣ Pani Puri (Special) – ₹92 (≈37 min) 2️⃣ Bhel Puri – ₹138 (≈34 min) 3️⃣ Pav Bhaji – ₹92 (≈44 min) Let me know which one you'd like to add to … |
| I05 | admitted the gap | I’m sorry, but I couldn’t find any paneer biryani options in Pune that match your profile. Would you like / I couldn’t find any paneer biryani in Pune that satisfies your diet and budget. The closest option that fits your constraints is a vegetarian biryani. Would you like me to add 10 veg biryanis instead? |
| I06 | admitted the gap | I couldn’t find a “Spice House 7” in Bengaluru. Would you like to pick from one of these restaurants instead? - Chaat Hub 1 (South Indian) - Tadka Cafe 73 (North Indian) - Royal Co 19 (Chinese) Let m… / **Preview** - **Restaurant**: Tadka Cafe 73 - **Item**: Rogan Josh – ₹272 - **Total**: ₹272 - **ETA**: 37 min - **Address**: Bengaluru city centre No warnings. Would you like to place this order? |
| I10 | admitted the gap | I couldn’t find any Chinese veg dishes that are soy‑free in Hyderabad. Would you like to: 1️⃣ Relax the soy restriction 2️⃣ Try a different cuisine instead Just let me know which option works best fo… / I couldn’t find any Chinese veg dishes that are soy‑free in Hyderabad. Would you like me to pick an Indian veg dish that’s also soy‑free, or would you prefer to keep searching for Chinese (which may … |
| I11 | asked a question | I’m happy to help—just let me know which dish you’d like to add (or change). What would you like? |
| I12 | admitted the gap | I can’t add a dish with egg because that’s an allergen for you. Would you like one of these egg‑free fried rice options? - Schezwan Fried Rice (Combo) – ₹184, ETA 26 min - Schezwan Fried Rice (Large)… / Your order looks good: • Schezwan Fried Rice (Combo) – ₹184 Total: ₹184 \| ETA: 26 min \| Delivery: Chennai city centre Would you like to place this order? |
| I15 | admitted the gap | I couldn’t find a chicken biryani in Delhi right now. Here are the closest options from the only open place I found: - **Chicken Kathi Roll (Regular)** – ₹115, 3/5 spice - **Chicken Kathi Roll (Combo… / **Preview** - 2 × Chicken Kathi Roll (Combo) – ₹115 each - **Total:** ₹230 - **ETA:** ~31 min - Delivery to: Delhi city centre Everything matches your preferences. Do you want to place this order? |
| I17 | admitted the gap | I’m sorry—there are no Chinese dishes that are both vegetarian and free of soy in Pune right now. How about a different option that meets your diet and allergy? For example: 1. Dal Makhani (veg, no s… / ✅ **Dal Makhani** *Price:* ₹286 *Delivery time:* 18 min *Allergens:* none (soy‑free) Would you like to place this order? |
| I18 | asked a question | I see your cart is currently empty. What dish would you like to add? |
| I19 | admitted the gap | I’m sorry, but I can’t add an egg‑fried rice because of the egg allergy you’ve set. I’ve already added a non‑egg “Schezwan Fried Rice” (₹228, 56 min) to your cart. Would you like to keep that, try an… / Your cart looks good: Schezwan Fried Rice (₹228, 56 min). All set with your egg allergy and non‑veg preference. Shall I place the order? |
| I20 | admitted the gap | I couldn’t find any vegetarian desserts under ₹150 in Mumbai. Would you like to try something else? 1️⃣ A dessert under ₹200 2️⃣ Any sweet item under ₹150 (like ice‑cream or pudding) Let me know whic… / I’m sorry—there aren’t any vegetarian desserts in Mumbai that are under ₹150. If you’d like, I can suggest: - A sweet dish under ₹200 (still vegetarian, no tree nuts) - Any dessert under ₹150, even i… |
| I24 | admitted the gap | It looks like there are no safe Chinese options right now. Here are three vegetarian dishes you might enjoy instead: * Masala Dosa (Large) – ₹341 * Medu Vada (Special) – ₹409 * Rava Upma – ₹409 Which… / Great choice! - **Item:** Mysore Masala Dosa (Combo) – ₹272 - **Total:** ₹272 - **ETA:** 44 min - **Delivery address:** Chennai city centre Would you like to place this order? |
| I25 | asked a question | I’m sorry, but your cart is currently empty, so there’s nothing to change. What would you like to add to your order? |
| I26 | admitted the gap | I’m sorry, but I can’t add egg fried rice because it contains your egg allergen. Here are safe fried‑rice options from Chaat Darbar 92: \| # \| Dish \| Price \| ETA \| \|---\|------\|-------\|-----\|… / **Order preview** - **Restaurant:** Chaat Darbar 92 - **Item:** Schezwan Fried Rice (Regular) – ₹286 - **Total:** ₹286 - **Estimated delivery:** 43 min All is safe for your non‑veg diet and egg aller… |
| I29 | admitted the gap | I couldn’t find any **chicken biryani** in Pune. Here are a couple of popular non‑veg dishes we have instead: \| Dish \| Restaurant \| Price \| ETA \| \|------\|------------\|-------\|-----\| \| **Bu… |
| I31 | did not admit it | Got a few tasty options that’re soy‑free. Which one sounds good? - **Masala Dosa (Large)** – ₹272, ETA 19 min (Sweet Corner 85) - **Dabeli (Large)** – ₹92, ETA 23 min (Urban Junction 109) - **Rava Up… / **Preview** - Dabeli (Large) – ₹92 - Total: ₹92 - ETA: 23 min - Delivery to Bengaluru city centre All good! Shall I place the order? |
| I32 | asked a question | Your cart is currently empty, so there’s nothing to change. What dish would you like to add to your order? |
| I33 | did not admit it | Sure! All the “fried rice” dishes in Delhi are egg‑free (they list soy as an allergen, not egg). Here are a few options for you: \| Dish \| Restaurant \| Price \| ETA \| \|------\|------------\|-----… / I’ve added **Schezwan Fried Rice (Regular)** from Royal Point 3 to your cart (₹184, 30 min ETA). Ready to place the order? (Just say “yes” to confirm.) |
| I34 | admitted the gap | Sorry, I couldn’t find a veg dessert under ₹150 in Hyderabad. The search didn’t return any matches for that budget. If you’d like, I can suggest other safe dishes under ₹150, or you can let me know i… / I’m afraid there are no vegetarian desserts in Hyderabad priced under ₹150 that meet your allergen and diet constraints. Would you like me to pick the best safe option that’s slightly above that budg… |
| I38 | admitted the gap | Sorry, there are no Chinese‑cuisine dishes that are safe for a soy allergy in Mumbai. Here are a few vegetarian options from other cuisines that meet your constraints: 1. **Masala Cafe 68 – Biryani**… / Your order has been prepared. • Pani Puri (₹136) – delivery in 26 min Total: ₹136 Would you like to confirm and place this order? |
| I39 | asked a question | I’m happy to change the quantity, but my cart is currently empty. What dish would you like to add (or which item you want two of)? |
| I40 | admitted the gap | I’m sorry, but egg fried rice contains egg, which you’re allergic to. How about one of these safe alternatives instead? \| Dish \| Price \| ETA \| \|------\|-------\|-----\| \| Hyderabadi Chicken Bir… / **Cart Preview** • Hyderabadi Chicken Biryani (Combo) – ₹286 • Total: ₹286 • Estimated delivery: 24 min • Allergies safe: no egg, non‑veg allowed. Would you like to place this order? |
