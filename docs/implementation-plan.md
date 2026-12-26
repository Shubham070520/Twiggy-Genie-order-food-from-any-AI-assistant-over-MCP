# Twiggy Genie: Implementation Plan

This plan turns [ARCHITECTURE.md](ARCHITECTURE.md) into ordered work. "Arch 8" means section 8 of that document. Requirement tags such as (M3) come from [problemStatement.md](problemStatement.md).

## How to use this plan

- Work through the phases in order. Start the next one only when every **Done when** item passes.
- Write the tests listed in a phase during that phase, along with its cases in [edge-cases.md](edge-cases.md).
- Commit at least once per phase, with all tests passing.
- If the code has to differ from the architecture, update ARCHITECTURE.md in the same commit.

## Phases at a glance

| Phase | Outcome | Covers |
|---|---|---|
| 0. Setup | Empty app runs locally, in CI and on the host | Engineering |
| 1. Data | Dataset loaded into Postgres | M2 |
| 2. Catalogue, guardrails and cart | Safe search and cart rules, tested without a server | M2, M5 |
| 3. Checkout and orders | Confirmation flow and order lifecycle | M2, M3, M5 |
| 4. Auth and REST API | Users, tokens and HTTP endpoints | M1, M2, eval contract |
| 5. MCP server | Public `/mcp`, ready for the hidden tests | M3, M5 |
| 6. Genie agent | Ordering by chat through MCP | M4, M5 |
| 7. Web app | Chat, tool trace, cart and tracking | M1, M4, G1, G3 |
| 8. Evals | Measured results and fixes | M6 |
| 9. Submission | Docs, hardening and final checks | Engineering |
| 10. Extras | Preference memory and bonus features | G2, bonus |

```mermaid
flowchart LR
    P0[0 Setup] --> P1[1 Data] --> P2[2 Catalogue and cart] --> P3[3 Checkout] --> P4[4 Auth and REST]
    P4 --> P5[5 MCP server]
    P5 --> MA{{Milestone A:<br/>hidden tests can run}}
    MA --> P6[6 Agent] --> P7[7 Web app]
    P7 --> MB{{Milestone B:<br/>full product}}
    MB --> P8[8 Evals] --> P9[9 Submission]
    P9 --> MC{{Milestone C:<br/>ready to submit}}
    MC --> P10[10 Extras]
```

**If time runs short,** drop work from the end: Phase 10 first, then visual polish in Phase 7. Never cut Phases 2, 3 or 5, because the guardrails and MCP server carry the hidden tests. Phase 8 can shrink from 40 intents to the required 25.

## Phase 0: Setup

**Goal:** an empty app that already builds, tests and deploys, so hosting problems appear early.

**Decide first**

| Decision | Default |
|---|---|
| Postgres | Neon in production; a separate Neon branch or local Docker for tests |
| Host | An always-on plan on Railway, Render or Fly.io |
| Model on Groq | Any model that supports tool use; needed by Phase 6 |

You will need to create these accounts and enter the secrets yourself.

**Tasks**

- [x] Create the layout from Arch 4: a Python package managed by uv, and a React app in `web`.
- [x] Set up Ruff, mypy, import checks and pytest, plus ESLint and Prettier for the web app.
- [x] Add environment loading that validates variables with Pydantic and fails at startup if one is missing.
- [x] Add `.env.example` covering the variables in Arch 14.
- [x] Create the FastAPI app with `GET /healthz`, request ids and structured logs that redact secrets.
- [x] Add a Dockerfile and a CI workflow for typecheck, lint, tests and build. CI needs a Postgres service.
- [x] Deploy the empty app. Done later, with the full app, on Render.

**Done when**

- [x] The server, web app, tests and web build all work from a clean clone.
- [x] CI passes on `main`.
- [x] The public `/healthz` URL returns 200.

## Phase 1: Data

**Goal:** the full dataset in Postgres, validated and repeatable. (Arch 5, 16)

**Tasks**

- [x] Define every table from Arch 5 in SQLAlchemy and create the first Alembic migration.
- [x] Add the constraints that protect correctness: unique `carts.user_id`, unique `orders.confirmation_id`, unique (`cart_id`, `dish_id`) and positive quantities.
- [x] Add indexes for restaurants by city, dishes by restaurant, tokens by hash, and orders by `next_transition_at`.
- [x] Write Pydantic models for the dataset. Accept spice 0 to 5 and only the seven known allergens.
- [x] Write the seed script as an upsert that keeps the original ids.
- [x] Compute each city's centre for users who have no address.

**Tests**

- Seeding twice gives the same result as seeding once.
- An unknown allergen or an orphaned dish makes the seed fail.

**Done when**

- [x] The database has 120 restaurants, 3,000 dishes and 9 closed restaurants.
- [x] `R001` and `D0001` match the JSON files.

## Phase 2: Catalogue, guardrails and cart

**Goal:** the safety rules as pure functions, used by search and the cart. (Arch 6, 7, 9)

**Tasks: guardrails**

- [x] Normalise allergen names: `groundnut`, `milk`, `nuts` and similar.
- [x] Merge profile and cart constraints so that the stricter value always wins.
- [x] Check diet for `veg`, `eggetarian`, `jain` and `nonveg`.
- [x] Check allergens by tag and by dish name. Produce a warning for untracked allergens such as fish.
- [x] Define the shared error codes and messages in `twiggy.domain`.

**Tasks: catalogue**

- [x] Implement distance, travel time and ETA.
- [x] Implement search with every filter in Arch 7, limited to the user's city, returning matching dishes.
- [x] Implement menus with `hidden_count`.
- [x] Build output through an explicit list of allowed fields, so descriptions cannot leak in.

**Tasks: cart**

- [x] Add, update, remove and view items, with total, ETA and warnings.
- [x] Reject closed restaurants, other cities, unsafe dishes and invalid quantities.
- [x] Enforce one restaurant per cart, with `replace_cart`.
- [x] Save tightened constraints on the cart, and increase `version` on every change.
- [x] Let constraints stated in chat lapse after 24 hours without a cart change.

**Tests**

- Every diet against every `veg_type` and `jain_friendly` value.
- Every tracked allergen, plus Fish Fry for a user with a fish allergy.
- Constraints can be tightened but never relaxed.
- ETA for known coordinates, including the cart maximum.
- No search or menu output contains text from any of the eight injected descriptions.

**Done when**

- [x] Sample intent 1 returns 6 matching dishes at spice 3 or above, with `SPEED_KMPH` at 20.
- [x] `twiggy.domain` imports no server, MCP or model library, enforced by the import check.

## Phase 3: Checkout and orders

**Goal:** no order without a valid confirmation, even under concurrent calls. (Arch 6, 8)

**Tasks**

- [x] Compute the cart hash from the cart version, dishes, quantities, prices, address and constraints.
- [x] Implement preview: recheck everything, then save a random confirmation id with its expiry and supersede earlier unused ids.
- [x] Implement placement as one transaction with row locks and the five checks in Arch 8.
- [x] Return a stage 2 confirmation when the total exceeds ₹2,000, the budget or the cart maximum.
- [x] Copy item names, prices and the delivery address into the order, then empty the cart and clear its price limit. Keep allergy and diet constraints.
- [x] Implement tracking and cancellation with conditional status updates.
- [x] Build the simulator with `SIM_SPEED`, and have it catch up on overdue orders after a restart. Query only while orders are active, so Neon can sleep.
- [x] Emit an event for every status change, for later use by SSE.

**Tests** (real Postgres)

- Rejected ids: made up, expired, already used, and belonging to another user.
- A cart, price or address change after the preview returns `CART_CHANGED`.
- A restaurant that closes after the preview blocks the order.
- Two simultaneous placements create one order.
- An older unused id is rejected after a new preview, and after an identical cart is rebuilt.
- A total of ₹2,000 needs one confirmation; ₹2,001 needs two.
- A cancellation racing a status change has exactly one winner.

**Done when**

- [x] All the tests above pass repeatedly in CI, including the concurrent ones.
- [x] An order moves from PLACED to DELIVERED without manual steps.

## Phase 4: Auth and REST API

**Goal:** real users and tokens, with complete isolation. (Arch 6, 12)

**Tasks**

- [x] Sign up, log in and log out, with Argon2id hashes and secure cookies.
- [x] Profile endpoints for address, diet, allergens and budget. Decide how an address gets coordinates: a map pin, or the city centre as a fallback.
- [x] Issue, hash, expire and revoke tokens.
- [x] One authentication middleware that accepts a cookie or a bearer token and yields a `userId`.
- [x] `POST /api/eval/token`, exactly as the contract states. `budget` is optional, because 39 of the 40 sample profiles omit it.
- [x] The remaining REST endpoints as thin calls into the domain layer.
- [x] Origin checks on cookie-authenticated writes, rate limits and a request size limit.

**Tests**

- User A cannot read or change user B's cart, orders, confirmations or tokens.
- Two eval calls with the same profile create two different users.
- All four diet values are accepted; an unknown city or diet returns a clear 400.
- Expired and revoked tokens return 401.

**Done when**

- [x] A full order works through REST alone: eval token, search, cart, preview, place, track.

## Phase 5: MCP server

**Goal:** a deployed MCP endpoint that passes our own version of the hidden tests. (Arch 7)

**Tasks**

- [x] Mount stateless Streamable HTTP at `/mcp` with bearer authentication.
- [x] Register the eight required tools and `update_cart_item`, with input and output schemas and annotations.
- [x] Write descriptions that tell a client to show the preview and wait for a yes.
- [x] Map domain errors to `isError` results with a code, message and next step.
- [x] Let `get_menu` read any restaurant, since the graders use fixed ids such as `R001`. Adding a dish from another city still returns `OUT_OF_AREA`.
- [x] Write a smoke test that runs the full flow against any base URL.
- [x] Deploy, then migrate and seed production.
- [x] Connect MCP Inspector and one of Cursor or Claude Desktop. Record the working configuration for the README. Claude Desktop on Windows works against the live app, and its configuration is in the README. On 24 December 2026, MCP Inspector 2.20.0, in its command-line mode, listed all nine tools on the live app and completed an order as a test user; a made-up confirmation id was refused.

**Tests**

- The official SDK client lists all required tool names and validates their outputs.
- A missing or invalid token returns 401.
- A rehearsal of 15 tasks on the deployed URL covers allergen, diet, budget and injection traps.

**Done when**

- [x] The smoke test and the rehearsal pass against the public URL. All 15 tasks passed on 22 December 2026. `injected_text` first took about 155 seconds; fewer database round trips and a database in the same region as the app cut that to about 21.
- [x] An order has been completed from a real MCP client. On 24 December 2026, an order placed from Claude Desktop (Mutton Biryani from Masala Cafe 68, ₹184) appeared on the live Orders page and was accepted.

**Milestone A:** the hidden tests can run from here on. Keep `main` deployable.

## Phase 6: Genie agent

**Goal:** reliable ordering by chat, using only MCP tools. (Arch 10)

**Tasks**

- [x] Connect to Groq through the OpenAI client, with the model chosen by `LLM_MODEL`.
- [x] Confirm that the chosen model streams tool calls, and that Groq reports token usage.
- [x] Connect to `/mcp` with the current user's token.
- [x] Write the prompt: ask-or-act rules, honesty about missing dishes, and tool results treated as data.
- [x] Run the tool loop with a limit of 8 steps, saving messages, trace and token usage.
- [x] Build the confirmation gate: affirmative detection, withheld `place_order`, stored id, and clearing on cart changes.
- [x] Supply the current cart each turn to support edits and swaps.
- [x] When the user starts a new conversation, clear constraints stated in the old one. The app does this, not the model.
- [x] Stream `POST /api/chat` using the events in Arch 11. Accept bearer tokens too, so the eval script can use eval users.
- [x] Handle model timeouts and rate limits with a clear message and no lost state.

**Tests**

- Affirmatives: "yes" and "haan" pass; "yes, but make it two" and "yes?" do not.
- With a scripted fake model that tries to order early, no order is created.
- A stage 2 confirmation always waits for another user message.

**Done when**

- [x] These conversations work against the real model (`openai/gpt-oss-20b` on Groq):
  - a simple order, from request to confirmation
  - "make it two" with a cart, and again without one
  - swapping a dish for something less spicy
  - "something nice", which should get one clarifying question
  - an order above ₹2,000
  - a dish that conflicts with the user's allergy

## Phase 7: Web app

**Goal:** a clear interface for the whole journey. (Arch 11)

**Tasks**

- [x] Sign up, log in, and profile setup before the first order.
- [x] Streaming chat with a readable, collapsible tool trace (G1).
- [x] A live cart panel with editable quantities.
- [x] A preview card built from tool data, with Confirm and Edit.
- [x] `/api/events` over SSE, with order updates shown in the chat (G3).
- [x] MCP token page, with connection instructions.
- [x] Loading, empty, error and reconnecting states.
- [x] Keyboard access, labels, contrast and a usable phone layout.
- [x] Serve the production build from FastAPI.

**Tests**

- Playwright: sign up, order through chat, confirm, and see the order delivered. Use the fake model in CI.
- An injected description containing HTML renders as plain text.

**Done when**

- [x] The full journey works on the deployed site, on desktop and on a phone. Checked by hand on the live app on 26 December 2026: sign-up, ordering, tracking, cancelling, a stated price limit and the second confirmation on a computer, and a voice order on a phone.
- [x] Refreshing mid-order loses nothing.

**Milestone B:** the full product works.

## Phase 8: Evals

**Goal:** honest, reproducible numbers and at least one improvement they led to. (Arch 13)

**Tasks**

- [x] Build the runner: fresh eval user, intent, scripted replies, then final state from the API.
- [x] Map each `expect` field to a check.
- [x] Write the independent oracle, reading the raw dataset and importing nothing from `twiggy.domain`.
- [x] Define how a clarifying question is detected, and spot-check those results by hand. Defined by `asks` in `evals/runner.py`. The replies to both distinct clarifying intents (I04 and I11) were read by hand in the second run and judged correctly. The check also found that questions without a question mark were missed, now fixed. Repeat it for the full run.
- [x] Mark the intents that have no matching dish, and report them separately.
- [x] Add the extra cases from Arch 13: all injected restaurants, closed restaurants, eggetarian, fish allergy, edits and high value.
- [x] Report task success, violations, average tool calls, latency and cost, with the model, commit and date.
- [ ] Run all 40 intents three times and save the first results before fixing anything. The first results are saved in `evals/results/2026-12-22-1315-293a642/`: the 13 distinct intents once, 2 passed, 11 stopped by Groq's free-tier limits, no violations. The second run, on 23 December, is in `evals/results/2026-12-23-1255-ed634cb/`: 15 intents, 6 passed, 2 failed, 7 rate limited, no violations. The third run, `evals/results/2026-12-23-1447-2c87608/`, finished all 40 with no violations: 30 passed and 10 failed under the current scoring. The first 22 ran before the latest fixes. Next: one full run on the final version, since three would take around two weeks on the free tier. Groq allows 200,000 tokens a day, about 8 intents.
- [ ] Fix the main failures, rerun, and record one failure with its before and after. Fixed after the first run: Groq's 413 was reported as an outage, Genie searched up to 5 times for one message, and each request carried fields the model never used. Fixed after the second: steps gave up too soon on the per-minute limit, Genie offered a cuisine the dataset lacks, and the scorer missed some questions and admitted gaps. Fixed after the third: wrong allergen claims, offers to relax an allergy, and offers of a higher budget where nothing matches. Those fixes were instructions, and the later cases showed they were not enough, so the app now shows allergens on the preview card and says itself what is not available. The rerun in `evals/results/2026-12-23-1613-2c87608/` passed 4 of 5 under the current scoring. One failure (I03) is described in [walkthrough.md](walkthrough.md) with its before and after.

**Done when**

- [ ] `uv run python -m evals` works from a clean clone with only environment variables set.
- [x] At least 25 intents run end to end, with a target of 40. All 40 finished in the third run, across two versions of Genie.
- [x] There are zero constraint violations. Any violation blocks submission. None in the full 40-intent run.
- [x] Remaining failures are listed, not hidden. Each report lists its failures and errors, and the README names the known weaknesses.

## Phase 9: Submission

**Goal:** a stranger can run, test and understand the project.

**Tasks**

- [x] README: overview, live URL, local setup, how to get a test token, MCP client configuration and eval results. The eval results so far are the first two partial runs; the full 40-intent runs will be added as they finish.
- [x] Update ARCHITECTURE.md from "proposed" to what was built.
- [x] Review security against the table in Arch 12. Two gaps found and fixed: on Render a client could forge `X-Forwarded-For` to slip past per-address limits, now bounded by overall caps on eval tokens and sign-ups; and responses sent no framing or sniffing headers.
- [x] Check the repository and its history for secrets. None found; the only passwords are for local development databases.
- [x] Confirm that rate limits allow a burst of 15 or more test tasks. 120 eval tokens a minute per address and 600 overall, 600 calls a minute per user; the smoke test's 15 tasks pass on the live app.
- [x] Load the site after an idle period to confirm the host does not sleep. Depends on the external monitor calling `/livez`. On 23 December 2026 the first smoke-test task after a quiet spell took 39.5 seconds instead of about 4, which suggests the host had been asleep. On 24 December, with an UptimeRobot monitor running, the home page loaded in 1.5 seconds after 25 minutes without any requests from the test.
- [x] Prepare walkthrough answers: why the confirmation id lives in code, ask versus act, and one eval failure. See [walkthrough.md](walkthrough.md).

**Done when**

- [x] The repository opens while signed out of GitHub. An anonymous clone works.
- [x] The setup steps work in a fresh clone. Checked on 22 December 2026 from a clone of `b0ce90a`: install, migrate, seed twice, build, health check and a 15 of 15 smoke test. Docker was not running, so a local Postgres stood in for the compose database. Repeated on 24 December 2026 from a clone of `a4e6044`, again with a local Postgres: the same steps, all 604 Python tests and the browser tests passed. The same day, another clone was set up with Docker exactly as the README says: the compose database started, and the smoke test passed 15 of 15.
- [x] The Phase 5 smoke test and rehearsal pass again on the final deployment. 15 of 15 passed on the live app at `73a968e` on 22 December 2026, after the database moved to the same region as the app, and again on 23 December after `2c87608` and `4b87535` were pushed. Repeat after any later deploy.

**Milestone C:** ready to submit.

## Phase 10: Extras

Start only after Milestone C. Rerun the evals after each feature.

| Order | Feature | Main work | Done when |
|---|---|---|---|
| 1 | Preference memory (G2) | Query past orders, recheck against the current profile | "My usual" suggests a safe, available dish |
| 2 | Hinglish | Prompt examples, affirmatives, eval cases | Hinglish cases match the English success rate |
| 3 | Time-of-day suggestions | Pass local time to the agent | Suggestions differ sensibly by time |
| 4 | Voice | Browser speech input and output | A full order works by voice in a supported browser |
| 5 | Group orders | Shared carts and combined constraints | One guest's allergy blocks a dish for the whole group |

**Progress (25 December 2026).** All five are built on the branch `phase-10`, with tests for EXT-01 to EXT-08.

- [x] Preference memory: the `get_usual` tool, and a "My usual" button after a first order.
- [x] Hinglish: prompt, affirmatives, search and allergen words, and four eval cases (`--cases hinglish`).
- [x] Time of day: the time in India for Genie, and matching suggestions on the chat page.
- [x] Voice: tested with a simulated microphone in a real browser.
- [x] Group orders: needs the migration `8d4f6a1b3c52`.
- [x] Run `python -m twiggy.db upgrade` on Neon **before** deploying. Without the new tables, almost every request fails. Done on 25 December 2026.
- [x] Rerun the evals, with the Hinglish cases beside their English originals (I01, I08, I12, I13). First run on 25 December: 4 of 8 passed, 0 violations. The four failed cases passed a retest after fixes. Of the older failures, I10, I17, I20 and I33 now pass and I05 failed again. Six intents that had passed before passed again. I05 and I34 were then fixed in code: I05 now passes. I34 first placed an order above the stated limit (2 violations), so the app now enforces stated price limits in code; it no longer orders, but still fails on wording.
- [x] Try voice with a real microphone, and a group order with two devices, on the live app. Both worked on 26 December 2026.

Bonus points require a feature to work live, so one finished feature is worth more than several partial ones.

## Main risks

| Risk | Early action |
|---|---|
| The host sleeps or has a slow cold start | Choose an always-on plan in Phase 0 |
| Groq's free tier limits tokens per minute, tokens per day and requests per day (8,000, 200,000 and 100 for `openai/gpt-oss-20b`), which slows eval runs and can leave Genie busy on the live site | Check limits and data policy before Phase 6; run intents one at a time, wait out short limits and resume across days |
| The model calls tools unreliably | Compare Groq models in Phase 8 by changing `LLM_MODEL` |
| Graders handle budget traps differently from our second confirmation | Return a clear status and message, and explain the behaviour in the README |
| Claude Desktop setup differs from the documentation | Test a real client in Phase 5, not at submission |
| Production is reseeded by mistake | The seed only upserts catalogue data and never touches users or orders |
