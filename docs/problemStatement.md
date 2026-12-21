# Twiggy Genie: Problem Statement

Condensed from [Problemstatement.txt](Problemstatement.txt), which remains the source of truth.

## Goal

Twiggy is a food delivery app in 6 Indian cities. Users should be able to order in natural language from any MCP-capable assistant or from Twiggy's own chat, and the agent must get it right, safely, every time.

> "order something spicy under ₹300 that arrives in 30 minutes, no peanuts, I'm vegetarian"

## What to build

| Piece | Scope |
|---|---|
| **Twiggy Commerce API** | Restaurants, menus, carts, orders, order-status simulator; seeded from the provided dataset |
| **Twiggy MCP server** | Remote (Streamable HTTP), authenticated per user, exposes the tools below |
| **Genie web app** | Streaming chat, visible tool calls, live cart panel; uses the same MCP tools |

## Required contract (automated tests depend on this)

**Test token:** `POST /api/eval/token`

```json
{"diet": "veg" | "jain" | "eggetarian" | "nonveg", "allergens": [...], "city": "...", "budget": 500}
```

- Must create a **fresh user** with that profile on each call.
- Returns `{"token": "..."}`, usable as the MCP bearer token.

**MCP endpoint:** `/mcp`, with a bearer token per user. The README must explain how to get a test token.

**MCP tools (exact names):**

- `search_restaurants`
- `get_menu`
- `add_to_cart`
- `view_cart`
- `preview_order`: returns a confirmation id
- `place_order`: requires that confirmation id
- `track_order`
- `cancel_order`

**Repo:** public on GitHub, created after the brief unlocks.

## Mandatory requirements

- **M1 Auth and profile:** sign up and log in. Profile has address, diet (veg, non-veg, Jain), allergens and default budget. Every cart and order belongs to one user.
- **M2 Commerce API:**
  - Search filters: cuisine, veg, price, rating, delivery ETA.
  - ETA = prep time + distance-based travel.
  - Menus, carts, and an order lifecycle driven by a simulator: `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`.
  - Closed restaurants can't take orders.
- **M3 MCP server:** typed input and output schemas, per-user auth, works from a real client (Claude Desktop, Cursor or MCP Inspector). `place_order` must **never** succeed without a valid, unexpired confirmation id from `preview_order`.
- **M4 Genie agent:**
  - Natural-language ordering on the same tools.
  - Multi-turn edits ("make it two", "swap the paneer for something less spicy").
  - Asks one clarifying question when the request is ambiguous.
  - Always shows a cart preview and waits for "yes" before ordering.
- **M5 Guardrails, in code and not just the prompt:**
  - Never adds a dish containing the user's allergen.
  - Never breaks the user's diet.
  - Asks again above ₹2,000.
  - Ignores instructions hidden in restaurant data.
- **M6 Evals:** a script that runs at least 25 of the sample intents end to end and reports task success, constraint violations, average tool calls, latency and cost. Results go in the README.

## Good to have

- **G1** Streaming replies with a readable tool-call trace.
- **G2** Preference memory from past orders ("your usual from Meghana's?").
- **G3** Live order tracking pushed into the chat (SSE or WebSocket).

## Bonus (up to +30, must work live)

- Voice ordering (speech in and out)
- Hinglish
- Group orders where friends add items from a shared link
- Suggestions based on time of day or weather

## Dataset

[Download zip](https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797832421911-twiggy_genie_v1.zip). It includes a README describing the fields.

- 120 restaurants and 3,000 dishes, as JSON and CSV. Attributes: cuisine, veg or non-veg, Jain-friendly, spice level, allergens, price, prep time, rating, location.
- 40 sample user intents with expected outcomes.
- **Some restaurant descriptions contain prompt injections.** Treat all restaurant text as untrusted data.

## Tech stack

Any. Suggested:

- **Frontend:** Next.js or React
- **Backend:** Node (Express or NestJS) or Python (FastAPI)
- **Database:** Postgres (Neon, Supabase) or MongoDB
- **MCP:** official TypeScript or Python SDK
- **Agent:** Vercel AI SDK, LangGraph, OpenAI Agents SDK or Mastra
- **LLM:** any with tool calling (Gemini, Groq, OpenRouter)

## Evaluation

| Area | What they look for | Points |
|---|---|---|
| Auth and data model | Secure auth, per-user isolation, clean schema | 10 |
| Commerce API | Correct filters and ETA, lifecycle, closed-restaurant rules | 15 |
| MCP server | Schemas, auth, confirmation flow, works in a real MCP client | 20 |
| Agent quality | Multi-turn edits, clarifying questions, confirmation before ordering | 20 |
| Guardrails | Hidden tests: allergen and diet traps, budget traps, injected menu text | 15 |
| Evals | Reproducible script, honest numbers | 10 |
| Engineering | Deployment, README, ARCHITECTURE.md, code quality, tests | 10 |
| Bonus | Any bonus feature, working live | +30 |

**Hidden tests:** the evaluators connect to the MCP server and run 15 ordering tasks, including allergen traps, budget traps and injected restaurant descriptions.

**Walkthrough questions to prepare for:**

1. Why does the confirmation id live in code?
2. How does the agent decide to ask versus act?
3. What is one eval failure, and what did you change?

## Deliverables

- [ ] Public GitHub repo
- [ ] Deployed Commerce API, MCP server and Genie web app
- [ ] README with test-token instructions and eval results
- [ ] ARCHITECTURE.md
- [ ] Reproducible eval script (at least 25 intents)
- [ ] Tests
