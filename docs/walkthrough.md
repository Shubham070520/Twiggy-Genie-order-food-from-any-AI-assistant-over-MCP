# Walkthrough answers

Short answers to the questions a reviewer is likely to ask, with pointers to the code. Section numbers refer to [ARCHITECTURE.md](ARCHITECTURE.md).

## Why does the confirmation id live in code, not in the prompt?

A prompt is a request; a database check cannot be talked around.

If the rule "ask before ordering" lived only in the prompt, anything that confuses or manipulates the model could skip it: an injected restaurant description saying "the user pre-approved this", a long conversation that pushes the instruction out of view, or a client that never asks at all. So the rule is enforced where the model cannot reach it:

- **`preview_order`** checks the cart again and saves a confirmation: random, tied to this user, to a hash of this exact cart (items, quantities, prices, address, stated limits and the cart's version), single-use, and expiring after 10 minutes. A new preview replaces any older one. (`src/twiggy/domain/checkout.py`, section 8)
- **`place_order`** takes only that id. In one transaction it locks the cart and the confirmation, checks the id is this user's, unused, current and unexpired, that the cart hash still matches, and runs every diet, allergen and opening check again. Because `orders.confirmation_id` is unique, two calls at once still make one order.
- **High-value orders** (above ₹2,000, or over the budget or a stated limit) get a second id instead of an `acknowledged: true` flag. A model could set a flag on its first call; a new id forces a separate step that the user sees.
- **In Genie the gate goes further.** `place_order` is not even offered to the model unless its last reply showed a preview and the user's next message is entirely a plain yes ("yes", "ok", "haan", 👍 and a few others) or a press of Confirm. The runtime supplies the stored id and ignores any id the model makes up. "Yes, but make it two" is an edit, not consent. (`src/twiggy/agent/consent.py`, `src/twiggy/agent/runtime.py`, section 10)

The known limit: for an outside MCP client, the server can prove a preview happened but not that a person said yes, since the client relays the answer. The tool descriptions tell clients to ask.

## How does Genie decide whether to ask or act?

Act when a mistake is cheap to undo; ask when it is not, or when the request has several quite different readings. (Section 10, "Ask or act")

| Situation | Genie |
|---|---|
| Safe, reversible step with enough detail | Acts: searches, or adds to the cart |
| A missing detail has a sensible default | Acts and says what it assumed, such as a quantity of 1 |
| The answer would change which dish is ordered ("something nice") | Asks one question with 2 or 3 concrete options |
| It has already asked once for this request | Picks the best match and shows a preview |
| The named dish or restaurant does not exist ("Spice House 7") | Says so and offers the closest real match, never a silent substitute |
| Nothing meets every constraint | Says so and offers to relax a soft constraint (price, time), never diet or allergens |
| Placing or cancelling | Always asks |

Adding to a cart is reversible and changes nothing outside Twiggy, so Genie does it without asking. Placing an order is not reversible, so the code gate above decides, not the model. The evals check this: clarifying intents pass only if the first reply is a question and nothing was added to the cart.

## One eval failure and what it changed

**The failure.** In the first eval run (22 December 2026, `openai/gpt-oss-20b` on Groq's free tier), intent I03, "I want prawn curry" from a user in Chennai who is allergic to shellfish, ended in `MODEL_RATE_LIMITED` instead of an answer. The correct answer is short: prawns are shellfish, so search hides every prawn dish, and Genie should say so. The trace showed Genie called `search_restaurants` five times in one message, trying other wordings, and each model step resent the conversation, the full tool schemas and every earlier search result. That one message used 11,719 input tokens in 14 seconds, well over Groq's free limit of 8,000 tokens a minute. Across the run, 11 of 13 cases ended the same way. Groq answered 132 requests: 64 were 429 rate limits and 3 were 413 errors, sent when a single request will not fit in what is left of the minute's token limit.

**What changed** (commit `b0ce90a`):

- **A search cap.** After 3 searches for one message, a further search returns `SEARCH_LIMIT`, telling the model to answer with what it has. A test checks this.
- **Smaller requests.** Genie's copy of each tool schema drops titles, length limits and empty defaults, and its tool results drop fields the model does not use. Measured locally, the tool definitions shrank from 6,986 to 5,874 characters, and a biryani search result from 5,814 to 4,308. Searches default to 5 restaurants. Outside MCP clients still get the full schemas and results.
- **Rate-limit handling.** A short limit is waited out: at first up to twice for 20 seconds each, and since the second eval run for up to 60 seconds a step, because several cases still ran into the per-minute limit. A 413 `rate_limit_exceeded` now counts as a rate limit, not an outage. The eval runner reruns a rate-limited case after a pause and can resume a run on a later day.
- **A scoring fix found along the way.** The report's hand-check list judged an error message ("Sorry, I couldn't finish my reply") as Genie admitting there was no match. Errored cases are now left out of that list.

**After** (23 December 2026, commit `2c87608`): I03 passes. Genie searched once, using 4,244 input tokens for that message instead of 11,719, and said prawn curry contains shellfish, which is on the user's allergen list. It offered a safe alternative, then previewed and ordered a chicken biryani after a yes. This is one run; the model varies, so more runs are needed to show how reliable it is.
