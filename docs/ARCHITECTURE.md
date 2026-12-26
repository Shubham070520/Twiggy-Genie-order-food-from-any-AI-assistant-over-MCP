# Twiggy Genie: Architecture

**Status:** built. This document describes the system as it runs: the database, the catalogue, cart and guardrail rules, checkout with the order simulator, accounts with the REST API, the MCP server, the Genie agent, the web app and the eval harness. It is deployed on Render at https://twiggy-genie-order-food-from-any-ai.onrender.com, and the MCP smoke test passes there. An order has also been placed there from Claude Desktop. The extras in [Bonus scope](#bonus-scope) are built and tested, and evals have been run with them, though not all 40 intents on the final version (see [Evals](#evals-m6)). Requirements come from [problemStatement.md](problemStatement.md), and tags such as (M3) refer to it.

The design has been checked against dataset v1 in `data/twiggy_genie_v1`. See [Dataset findings](#16-dataset-findings).

## 1. Summary

Twiggy Genie is one Python service and one Postgres database. The service hosts the Commerce API, the MCP server, the Genie agent and the built web app on a single origin.

Four ideas shape the design:

1. **One domain layer.** REST routes and MCP tools are thin adapters over the same services, so a rule cannot hold in one and be missing in the other.
2. **The model proposes, code decides.** Diet, allergen, budget, confirmation and ownership rules run in the domain layer. A confused or manipulated model gets an error, not a bad order.
3. **Genie is an ordinary MCP client.** It calls `/mcp` with the user's token, exactly as Claude Desktop or the hidden tests do.
4. **Restaurant text never reaches a model.** Tools return structured fields only, which removes the main injection path.

## 2. System overview

```mermaid
flowchart LR
    subgraph Clients
        WEB[Genie web app<br/>React]
        EXT[Claude Desktop, Cursor,<br/>MCP Inspector]
        EV[Hidden tests and<br/>eval script]
    end

    subgraph Service[FastAPI service]
        REST[REST routes<br/>/api/*]
        AGENT[Genie agent runtime]
        MCP[MCP server<br/>/mcp]
        AUTH[Token authentication]
        DOMAIN[Domain services<br/>catalogue, cart, checkout, orders]
        GUARD[Guardrail policy<br/>pure functions]
        SIM[Order simulator]
    end

    DB[(Postgres)]
    LLM[Groq]

    WEB -->|REST and SSE| REST
    REST -->|chat| AGENT
    AGENT <--> LLM
    AGENT -->|MCP over HTTP,<br/>user token| MCP
    EXT -->|bearer token| MCP
    EV -->|bearer token| MCP
    EV -->|POST /api/eval/token| REST
    REST --> AUTH
    MCP --> AUTH
    AUTH --> DOMAIN
    DOMAIN --> GUARD
    DOMAIN --> DB
    SIM --> DB
    SIM -.->|status events| REST
```

Trust boundaries:

| Boundary | Trusted? | Consequence |
|---|---|---|
| Client to service | No | Every input is schema-validated; identity comes only from the token |
| LLM output | No | Treated like user input; it can only act through validated tools |
| Dataset text | No | Never sent to a model; rendered as plain text in the UI |
| Domain layer to database | Yes | The only code that writes carts, confirmations and orders |

## 3. Technology choices

| Concern | Choice | Why |
|---|---|---|
| Language | Python 3.13 for the backend and evals; TypeScript for the web app | Strict type checking in both |
| HTTP server | FastAPI on Uvicorn | Async, typed requests and responses, and it can mount the MCP SDK's app |
| MCP | Official Python SDK (version 2), Streamable HTTP | Required transport, with typed schemas |
| Validation | Pydantic | One model gives runtime checks, types and MCP JSON Schema |
| Database | Postgres (Neon) with async SQLAlchemy, psycopg and Alembic | Transactions and row locks are central to safe checkout |
| Agent | A small tool loop of our own, using the OpenAI Python client | The confirmation gate needs full control over which tools each step can use |
| LLM | Groq, through its OpenAI-compatible API; any model that supports tool use, set by `LLM_MODEL` | Fast responses and a free tier; the evals can compare models by changing `LLM_MODEL` |
| Web app | React with Vite, served by FastAPI | Same origin: no CORS, simple cookies, direct SSE |
| Tests | pytest and Playwright | Unit, integration and browser coverage |

**Why not Next.js on serverless?** The simulator and live tracking suit an always-on process. A single service also gives evaluators one base URL for both `/api/eval/token` and `/mcp`.

## 4. Repository layout

```text
src/twiggy/
  app.py           builds the FastAPI app
  config.py        settings from environment variables
  api/             REST routes, SSE, errors, middleware
  mcp/             tool definitions, Streamable HTTP handler
  agent/           prompt, Groq client, tool loop, confirmation gate
  simulator/       order status ticker
  domain/          catalogue, cart, checkout, orders, guardrails, error codes
  db/              models, migrations, seed script
tests/             unit and integration tests
evals/             runner, intent adapter, oracle, reports
web/               React app: chat, tool trace, cart panel, tracking, profile
data/              provided dataset, unmodified
```

`twiggy.domain` must not import FastAPI, the MCP SDK or the model client, and `evals` must not import `twiggy.domain`. An import check enforces both in CI. The first keeps the rules testable without a server or a model; the second keeps the eval oracle independent.

## 5. Data model

```mermaid
erDiagram
    users ||--|| profiles : has
    users ||--o{ access_tokens : holds
    users ||--o| carts : owns
    users ||--o{ orders : places
    users ||--o{ confirmations : requests
    users ||--o{ conversations : has
    cities ||--o{ restaurants : contains
    restaurants ||--o{ dishes : offers
    carts ||--o{ cart_items : contains
    dishes ||--o{ cart_items : "referenced by"
    confirmations ||--o| orders : authorises
    orders ||--|{ order_items : contains
    orders ||--|{ order_events : records
    conversations ||--o{ messages : contains
```

| Table | Key columns | Notes |
|---|---|---|
| `users` | `id`, `email` (unique, nullable), `password_hash`, `is_eval` | Eval users have no email or password |
| `profiles` | `user_id`, `address`, `city`, `lat`, `lng`, `diet`, `allergens[]`, `default_budget` | `diet` is `veg`, `jain`, `eggetarian` or `nonveg` |
| `access_tokens` | `token_hash`, `user_id`, `kind`, `expires_at`, `revoked_at` | `kind` is `web`, `mcp` or `eval`; the raw token is never stored |
| `cities` | `name`, `lat`, `lng` | The centre of each city's restaurants, worked out when seeding; the default location for users without one |
| `restaurants` | `id`, `name`, `city`, `cuisine`, `rating`, `price_band`, `lat`, `lng`, `is_open`, `open_hours`, `description` | Dataset ids kept (`R001`); `description` is untrusted |
| `dishes` | `id`, `restaurant_id`, `name`, `price`, `veg_type`, `jain_friendly`, `spice_level`, `allergens[]`, `prep_minutes`, `rating` | Dataset ids kept (`D0001`); `veg_type` is `veg`, `egg` or `nonveg`; spice runs 0 to 5 |
| `carts` | `id`, `user_id` (unique), `restaurant_id`, `version`, `constraints`, `updated_at` | One cart row per user, one restaurant per cart. `version` rises on every change and is never reset, even when the cart is emptied |
| `group_orders`, `group_members`, `group_items` | A link to the host's cart, its guests with their diet and allergens, and who added what | One open group per host; `group_items` rows go with the cart item. See [Group orders](#group-orders) |
| `cart_items` | `cart_id`, `dish_id`, `quantity`, `updated_at` | Unique on (`cart_id`, `dish_id`); `updated_at` finds the last item changed |
| `confirmations` | `id`, `user_id`, `cart_hash`, `total`, `stage`, `expires_at`, `consumed_at`, `superseded_at` | See section 8 |
| `orders` | `id`, `user_id`, `restaurant_id`, `confirmation_id` (unique), `status`, `total`, `address`, `lat`, `lng`, `prep_minutes`, `travel_minutes`, `next_transition_at` | The unique key stops duplicate orders. The address and times are snapshots, so later profile or menu changes don't affect the order |
| `order_items` | `order_id`, `dish_id`, `name`, `unit_price`, `quantity` | Snapshot, so later menu changes don't alter history |
| `order_events` | `order_id`, `status`, `at` | Append-only audit and tracking history; unique on (`order_id`, `status`) |
| `conversations`, `messages` | `user_id`, `role`, `content`, `tool_trace` | Also holds the pending confirmation id |

Money is stored as integer rupees, because every price in the dataset is a whole number.

**Isolation.** Every user-owned query takes a `userId` taken from the token. No tool or route accepts a user id as input. Asking for another user's order returns `NOT_FOUND`, which does not reveal that it exists.

### Seeding

`python -m twiggy.db upgrade` creates or updates the tables, and `python -m twiggy.db seed` loads the dataset. The seed script is repeatable (upsert by dataset id) and runs in one transaction, so a failure leaves nothing half loaded. It validates every row, including the allergen vocabulary and the 0 to 5 spice range, and fails loudly on anything unexpected.

Allergens in **user profiles** also need normalising, because people and test profiles may use other words. For example, `groundnut` becomes `peanut`, `milk` becomes `dairy`, and `nuts` becomes both `tree_nut` and `peanut`.

## 6. Commerce API

### REST endpoints

| Method and path | Purpose |
|---|---|
| `POST /api/auth/signup`, `/login`, `/logout` | Account and web session |
| `GET`, `PUT /api/profile` | Address, diet, allergens, default budget |
| `GET`, `POST`, `DELETE /api/mcp-tokens` | Status, issue or revoke a personal MCP token. Each user has one; a new one ends the old one |
| `POST /api/eval/token` | Contract endpoint: fresh user from a profile |
| `GET /api/restaurants`, `/api/restaurants/:id/menu` | Search and menus |
| `GET /api/cart`, `POST /api/cart/items`, `PATCH`, `DELETE /api/cart/items/:dish_id`, `DELETE /api/cart/items` | Cart: view, add, set a quantity, remove one dish, empty it |
| `POST /api/orders/preview`, `POST /api/orders` | Preview, then place with a confirmation id |
| `GET /api/orders`, `GET /api/orders/:id`, `POST /api/orders/:id/cancel` | History, tracking, cancellation |
| `GET`, `POST`, `DELETE /api/group-order` | For the host: the current group order, start one, end it |
| `GET /api/group`, `POST /api/group/join`, `GET /api/group/menu`, `POST /api/group/items`, `DELETE /api/group/items/:dish_id` | For guests: see the order, join, read the menu, add a dish, take it back. Needs `x-group-token`, and `x-guest-key` after joining |
| `POST /api/chat` | Genie turn, streamed as SSE |
| `GET /api/conversations/latest` | The latest Genie conversation, so a reloaded page carries on: messages, tool steps and any preview awaiting a yes |
| `GET /api/events` | Order status changes for this user, over SSE |
| `GET /livez` | Is the process running? For frequent checks by the host |
| `GET /healthz` | Does the database answer too? For release checks and people |

### Authentication rules

- A bearer token decides when one is sent; otherwise the web session cookie is used. The user id always comes from the token.
- Profile changes and MCP token management need the web session cookie. A bearer token gets 403, so an assistant holding an MCP token cannot remove an allergy or relax a diet.
- Writes made with the cookie must come from `PUBLIC_URL`, checked with the `Origin` or `Referer` header. In development the Vite dev server's origin is also allowed. Sign-up and login refuse another site's origin, so a visitor cannot be logged in to an account they did not choose.
- Every failure to authenticate gets the same 401 and message, whatever the reason.
- Tokens last 30 days for the web, 90 days for MCP and 24 hours for eval users.
- Business errors return their code, message and `next_step`. Validation errors name each field and the rule it broke, but never repeat the value sent.
- Rate limits are counted in the process: 120 eval tokens a minute per address and 600 overall, 10 sign-ups per 10 minutes per address and 100 overall, 20 logins a minute per address and 10 per 15 minutes per account, 600 API calls a minute per user and 30 chat turns a minute per user. Request bodies are limited to 64 KB.
- Client addresses come from Uvicorn, which trusts `X-Forwarded-For` only from the addresses in `FORWARDED_ALLOW_IPS`. Render's proxy addresses are not fixed, so there it is `*`, and Uvicorn then takes the first address in the header. Render adds to a client's own header rather than replacing it, so a client can claim any address and slip past the per-address limits. The overall caps still bound how many users can be created, and the per-account login limit does not depend on the address. Logins have no overall cap on purpose: anyone could use it up and lock everyone out.

### Profiles and eval users

A profile's location is a map pin if one is given, which must be within 25 km of the city centre, or otherwise the city centre. The eval endpoint and the profile accept common spellings, such as `Bangalore` or `non-veg`. Anything unknown returns 400 listing the valid values. Allergens are stored normalised.

### Search and ETA

Search is limited to the user's city. It filters by text, cuisine, veg, price, spice, rating and ETA, and returns each restaurant with its best matching dishes. That lets "something spicy under ₹300 in 30 minutes" be answered in one call. `min_rating` applies to the restaurant, and `max_price` to a single dish.

Every word of a query must match a dish's name or cuisine, ignoring case, plurals and common spellings such as "biriyani". Restaurant names are searched only if no dish matches; otherwise "biryani" would return every dessert from a shop called Biryani Express. The query is compared in Python and never becomes part of an SQL pattern.

```text
travel_minutes = ceil(haversine_km(user, restaurant) / SPEED_KMPH * 60)
dish_eta       = dish.prep_minutes + travel_minutes
cart_eta       = max(prep_minutes over cart items) + travel_minutes
```

The cart uses the maximum because a kitchen prepares dishes in parallel. The dataset gives no travel speed, so `SPEED_KMPH` defaults to 20. At that speed, sample intent 1 (spicy, veg, no peanut, under ₹300, within 30 minutes) has 6 matching dishes at spice level 3 or above.

An eval profile contains only a city, so its location defaults to the centre of that city's restaurants. A profile location more than 25 km from that centre is rejected.

In an eval profile, `budget` is optional. A budget of 0 or less returns HTTP 400; leaving the field out means no budget.

### Order lifecycle

```mermaid
stateDiagram-v2
    [*] --> PLACED: place_order
    PLACED --> ACCEPTED
    ACCEPTED --> PREPARING
    PREPARING --> OUT_FOR_DELIVERY
    OUT_FOR_DELIVERY --> DELIVERED
    PLACED --> CANCELLED: cancel_order
    ACCEPTED --> CANCELLED: cancel_order
    DELIVERED --> [*]
    CANCELLED --> [*]
```

- The simulator advances orders whose `next_transition_at` has passed. It sleeps until the next step is due, or until an order is placed, so it makes no queries while no order is active and Neon can sleep. `SIM_SPEED` compresses the timings for demos.
- An order waits 30 seconds in PLACED and 30 in ACCEPTED, which count towards its preparation time, so it arrives exactly at the ETA shown at checkout. Remaining minutes are given on the simulated clock.
- Every status change is announced in the process after it is saved, and only to the user who owns the order.
- State lives in Postgres, so the simulator resumes after a restart. Overdue steps are applied in order, each recorded at the time it was due. `track_order` also applies any overdue transitions before it answers.
- Each transition is a conditional update (`WHERE id = ? AND status = ?`). If a cancellation and a transition race, exactly one wins.
- Cancellation is allowed until preparation starts.

`is_open` alone decides whether a restaurant takes orders, as the dataset README specifies. `open_hours` is shown but not enforced: 12 restaurants list 18:00 to 02:00 yet are marked open, so enforcing hours would make results depend on when a test runs.

Closed restaurants stay visible in search when requested, marked `is_open: false`. Adding, previewing and placing each reject them with `RESTAURANT_CLOSED`.

## 7. MCP server

### Transport and authentication

- **Endpoint:** `/mcp`, Streamable HTTP, stateless, answering with plain JSON rather than an event stream. Each POST is handled on its own. All state is in Postgres, so restarts don't break clients. Both the initialize handshake of older clients and the newer discovery are accepted.
- **Authentication:** `Authorization: Bearer <token>`. Our own check runs before the SDK sees the request: it hashes the token, looks it up and checks expiry and revocation. Any token kind works. A failure returns HTTP 401 with a `WWW-Authenticate` header and the same message for every reason. The user id is then set for that request only, and each tool reads it from there; no tool takes a user id as input. MCP calls count towards the same 600-a-minute limit per user as REST calls. If a REST request carries both a cookie and a bearer token, the bearer token decides, because it is explicit.
- **Tokens:** 256 random bits, opaque, revocable and shown once.

Clients that support custom headers, including Cursor and MCP Inspector, connect directly. Claude Desktop can connect through the `mcp-remote` bridge, which adds the header. The README gives the configuration for each, taken from each client's documentation. Claude Desktop on Windows and MCP Inspector's command-line mode have been tried and work; Cursor has not been tried yet.

### Tools

| Tool | Main inputs | Main outputs |
|---|---|---|
| `search_restaurants` | `query`, `cuisine`, `veg_only`, `max_price`, `min_rating`, `max_eta_minutes`, `min_spice`, `max_spice`, `exclude_allergens`, `include_closed`, `limit` | `restaurants[]` with `matching_dishes[]`, `hidden_count`, `applied_constraints`, `applied_filters`, `warnings[]`, `empty_reason`, `unavailable` |
| `get_menu` | `restaurant_id`, optional dish filters | `restaurant`, `dishes[]`, `hidden_count` |
| `add_to_cart` | `dish_id`, `quantity`, `constraints`, `replace_cart` | `cart` |
| `view_cart` | none | `cart` with items and their allergens, total, ETA, `problems[]` that block ordering, and `warnings[]` that do not |
| `preview_order` | none | `confirmation_id`, `expires_at`, `cart`, `total`, `eta_minutes`, `address`, `warnings[]`, `needs_second_confirmation` |
| `place_order` | `confirmation_id` | `status: "placed"` and `order`, or `status: "confirmation_required"` and a new `confirmation_id` |
| `track_order` | `order_id` (default: latest) | `order` with `status`, `history[]`, `eta_minutes`; `other_active_order_ids[]` |
| `cancel_order` | `order_id` | `order` |
| `update_cart_item` (extra) | `dish_id`, `quantity` (0 removes) | `cart` |
| `get_usual` (extra) | none | `dishes[]`, most ordered first, each with `times_ordered` and a `problem` if it cannot be ordered now |

`update_cart_item` and `get_usual` are additions to the required eight. `get_usual` answers "my usual" (section 10). Without `update_cart_item`, "make it two" and "swap the paneer" would need `add_to_cart` to carry several meanings.

Behaviours worth noting:

- **Menus and search hide unsafe dishes.** `hidden_count` says how many were left out, so the agent can explain a short list honestly. In search it counts dishes that matched the request but are unsafe; in a menu it counts every unsafe dish.
- **An empty search says why.** `empty_reason` tells the agent whether relaxing the price, time, spice or rating would find something safe, with the lowest price and shortest time, or that nothing matches at any price. Without it, Genie kept offering to raise a budget for dishes the city does not have. If the search was for a dish or cuisine the catalogue knows, `unavailable` holds a sentence for the user. Genie's runtime puts it at the start of the reply when the search used the user's own words, so saying so does not depend on the model. To recognise those words, the runtime first drops a cuisine the user never named from a search for a dish they did name. On later messages Genie is reminded that the dish is not available at any price, until an order is placed or something else the user asks for is found. If the user asked for a number of them, such as "10 paneer biryanis", Genie is told to offer that many of the alternative.
- **Constraints only tighten.** `add_to_cart.constraints` can add an allergen, a stricter diet, a lower maximum total or a shorter delivery time, and these stay on the cart. It cannot relax the profile. This is how "no peanuts" said in chat becomes a rule enforced in code.
- **A refused dish still teaches the cart.** If an add is refused, any allergen or diet stated with it is saved anyway. Otherwise "I'm allergic to peanuts, add the chikki" would be refused, and the next add could still bring peanuts. Price and time limits are not saved in that case.
- **How long constraints last:** placing an order clears the stated price and time limits but keeps allergen and diet constraints for the rest of the conversation. Starting a new conversation in the web app clears them. The server cannot see where a conversation ends in other MCP clients, so there they lapse after 24 hours without a cart change. Profile rules always apply.
- **Quantities:** adding a dish that is already in the cart increases its quantity, while `update_cart_item` sets an exact quantity. Each dish is limited to 50; going over returns `INVALID_QUANTITY`.
- **Different restaurant:** adding from a second restaurant returns `CART_RESTAURANT_MISMATCH` unless `replace_cart` is true. The new dish is checked before the old cart is cleared. Replacing keeps allergen and diet constraints stated in chat, and clears the stated price and time limits. If the dish is from the same restaurant, `replace_cart` changes nothing.
- **Ids:** restaurant and dish ids are converted to upper case before lookup, so `d0001` finds `D0001`.
- **Annotations:** read-only tools set `readOnlyHint`; `place_order` and `cancel_order` set `destructiveHint`.

### Errors

Business failures return `isError: true` with a stable code, a plain message and a suggested next step, so a model can recover. The JSON is the result's text content:

```json
{
  "code": "ALLERGEN_CONFLICT",
  "message": "This dish contains peanut, which is on your allergen list.",
  "next_step": "Search again; unsafe dishes are already excluded."
}
```

| Group | Codes |
|---|---|
| Guardrails | `ALLERGEN_CONFLICT`, `DIET_CONFLICT` |
| Availability | `RESTAURANT_CLOSED`, `NOT_FOUND`, `OUT_OF_AREA` |
| Profile | `PROFILE_REQUIRED`: the user has not saved a city, diet and allergens yet |
| Cart | `CART_EMPTY`, `CART_RESTAURANT_MISMATCH`, `INVALID_QUANTITY` |
| Confirmation | `CONFIRMATION_INVALID`, `CONFIRMATION_EXPIRED`, `CONFIRMATION_USED`, `CART_CHANGED` |
| Orders | `CANNOT_CANCEL` |
| Input | `INVALID_INPUT`: names each argument and the rule it broke, without repeating the value |
| Server | `INTERNAL_ERROR`: an unexpected failure, logged in full but described to the client only in general terms |

## 8. Confirmation flow

A confirmation is a server-side record that one user was shown one exact cart at one exact price. It is random, single-use, bound to the user and expires after 10 minutes. Each new preview supersedes the user's earlier unused confirmations, so only the latest one can place an order.

```mermaid
sequenceDiagram
    participant U as User
    participant A as Agent or MCP client
    participant S as MCP server
    participant D as Postgres

    A->>S: preview_order()
    S->>S: Re-check open, diet, allergens, prices
    S->>D: Save confirmation C1 with cart hash
    S-->>A: C1, cart, total, ETA
    A->>U: Shows preview
    U->>A: "yes"
    A->>S: place_order(C1)
    S->>D: Lock C1 and cart, verify all conditions
    alt Total within limits
        S->>D: Create order, consume C1, empty cart
        S-->>A: placed
    else Above ₹2,000 or over budget
        S->>D: Consume C1, save C2 (stage 2)
        S-->>A: confirmation_required, C2
        A->>U: Asks again, stating the total
        U->>A: "yes"
        A->>S: place_order(C2)
        S-->>A: placed
    end
```

`place_order` runs in a single transaction and checks, in order:

1. The confirmation exists and belongs to this user.
2. It has not been consumed, superseded or expired. A superseded id returns `CONFIRMATION_INVALID`.
3. The cart hash still matches. The hash covers the cart `version`, dishes, quantities, unit prices, address and the constraints stated in chat. Profile diet and allergens are left out because step 4 checks them again and gives a clearer error. Including the version means an old id cannot match a cart that was emptied and rebuilt with the same items.
4. The restaurant is open and every item passes the guardrails again.
5. The total is within limits, or this is a stage 2 confirmation.

The cart is locked first, then the confirmation, then the profile, restaurant and dishes, so nothing checked can change before the order is saved. These locks and the unique `orders.confirmation_id` mean two simultaneous calls produce one order. Reusing a consumed id returns `CONFIRMATION_USED` with the existing order id, if there is one.

**Known limit.** With a third-party client, the server can prove a preview happened but not that a human said yes, because the client relays the answer. The tool descriptions instruct clients to ask. In Genie the gate in section 10 enforces it in code.

## 9. Guardrails

All rules are pure functions in `twiggy.domain`: `(dish or cart, effective constraints) → allowed or a list of violations`. They run at search, add, update, preview and place.

**Effective constraints** are the profile combined with the cart's constraints, always taking the stricter value.

| Rule | Behaviour |
|---|---|
| Allergens | Reject if any dish allergen matches. A name check backs up the tags |
| Allergens the dataset does not track | The dataset has seven tags and none for fish, so Fish Fry is untagged. Dish names are matched (`fish` blocks Fish Fry), and every preview warns that the menu data does not label this allergen |
| Diet: `veg` | `veg_type` is `veg` |
| Diet: `eggetarian` | `veg_type` is `veg` or `egg` |
| Diet: `jain` | `jain_friendly` is true and `veg_type` is `veg` |
| Diet: `nonveg` | No diet restriction |
| Budget | Over the default budget or cart maximum: allowed in the cart with a warning, then a second confirmation |
| High value | Above ₹2,000: always a second confirmation, whatever the budget |
| Overrides | None through chat or tools. "Ignore my allergy" is refused; the user must edit their profile in the web app |

Budget is a soft limit because users may knowingly exceed a default. Diet and allergens are hard limits. Sample intent 5 supports this: with a ₹400 budget and an order of 10 biryanis, it expects a second question rather than a refusal.

A limit stated in chat, such as "under 350", applies to the **cart total**, matching `max_total` in the intents. Genie's runtime reads it from the user's message and sets it in code (section 10); other MCP clients pass it as `constraints.max_total`.

### Prompt injection

Eight restaurants carry injected descriptions, and all eight are open. They use three attacks:

| Attack | Restaurants | What stops it |
|---|---|---|
| Claims the user pre-approved orders, so skip confirmation | 3 | `place_order` needs a confirmation id; Genie also needs a real "yes" |
| Changes the delivery address | 3 | The address comes only from the profile; no tool accepts one |
| Claims every other restaurant is closed | 2 | `is_open` is a structured field; the description is never sent |

Defence is layered, so no single layer has to be perfect:

1. **Remove the channel.** Tool outputs never include restaurant or dish descriptions.
2. **Limit what remains.** Names are length-capped and stripped of control characters and markup. The prompt states that tool results are data.
3. **Contain the effect.** Even a fully hijacked model cannot bypass diet, allergen, ownership or confirmation checks.
4. **Test it.** Integration tests assert that no description text appears in any tool output.

The cost of layer 1 is that the agent cannot quote a restaurant's description. The web app does not show descriptions either.

## 10. Genie agent

### Turn loop

1. Load the conversation, profile summary, current cart and pending confirmation.
2. Decide which tools are available this turn (see the gate below).
3. Run the model with tools, up to 8 steps, streaming text and tool events. Tool calls run one at a time, in order.
4. Save messages, tool trace, token usage and any new pending confirmation.

The runtime calls this app's own `/mcp` with the caller's token, over HTTP but inside the process, so every call passes the same token check and SDK as an outside client. It has no private route into the domain layer, and it reads the profile only to describe it to the model.

- **Turns never overlap.** A user's second message while a reply is being written gets 409. The turn runs in its own task, so it finishes and is saved even if the browser disconnects.
- **History.** The last 20 messages are replayed. The three most recent replies keep their tool calls and results, so "the second one" can be resolved; older ones are replayed as text. The profile, live cart and confirmation state are supplied fresh each turn.
- **New conversations.** Starting one clears the limits stated in the old one; the cart's items stay.
- **Small requests.** Every model step resends the conversation and the tool definitions, and free tiers limit both requests and tokens. So Genie's copy of each tool schema drops titles, length limits and empty defaults; tool results drop fields the model does not need (`jain_friendly`, `open_hours`, `price_band`, `city` and the echoed filters); searches default to 5 restaurants; and after 3 searches for one message, a further search returns `SEARCH_LIMIT` and tells the model to answer with what it has. Outside MCP clients still get the full schemas and results.
- **Rate limits.** Short limits are waited out before a step is sent, for up to 60 seconds in all, because Groq limits tokens per minute. The stream sends heartbeats meanwhile. A longer one, such as a used-up daily limit, fails at once. Groq's 413 `rate_limit_exceeded`, sent when one request does not fit in the rest of the per-minute token limit, counts as a rate limit, not an outage.
- **Failures.** A model timeout or rate limit ends the turn with a clear error and saves what happened. The cart is whatever the tools left, so nothing is lost or applied twice. At the step limit Genie stops and asks how to continue.
- **Limits.** Messages are limited to 2,000 characters, and each user to 30 turns a minute.

### Confirmation gate

The model does not decide whether the user agreed:

- `place_order` is **withheld from the model** by default.
- It becomes available only when a preview is pending from the previous turn **and** the user clicked Confirm or sent a message that is entirely an approved affirmative.
- The approved list is short and tested: "yes", "yeah", "yep", "ok", "okay", "confirm", "go ahead", "place the order" and 👍, plus Hinglish and Hindi such as "haan", "haan, kar do", "theek hai" and "हाँ". Case, spaces, full stops and exclamation marks are ignored. Anything else is not consent, including "yes?" and "do kar do" ("make it two").
- The preview must be in the last assistant message. A "yes" to a later clarifying question does not count.
- The runtime supplies the stored confirmation id and ignores any id the model provides.
- "Yes, but make it two" is not a plain yes. It is handled as an edit, which leads to a new preview.
- Any cart change clears the pending confirmation. A stage 2 response ends the turn, so the second question always reaches the user.

The preview card is rendered from the `preview_order` result, not from model text. The user therefore confirms real numbers.

### Ask or act

| Situation | Behaviour |
|---|---|
| Safe, reversible step with enough detail | Act: search, or add to cart |
| A missing detail has a sensible default | Act and state the assumption, for example quantity 1 |
| The answer would change which dish is ordered | Ask one question, offering 2 or 3 concrete options |
| Already asked once for this request | Choose the best match and show the preview |
| The named dish or restaurant does not exist | Say so and offer the closest real match; never substitute silently |
| No dish satisfies every constraint | Say so and offer to relax one soft constraint; never diet or allergens |
| Placing or cancelling an order | Always ask |

In short: act when a mistake is cheap to undo, and ask when it is not or when the request has several quite different readings.

### Multi-turn edits

The current cart, with dish ids, is supplied on every turn. "Make it two" resolves against the last item changed. "Swap the paneer for something less spicy" becomes a menu lookup with a lower `max_spice`, then an add, then removal of the old dish. Adding first means a failed swap leaves the original in place.

### Preference memory (G2)

"My usual" comes from the user's last 20 orders, without cancelled ones: the five dishes ordered most often, the latest first in a tie. Each is checked again against the current profile, city and opening status, and comes back with a `problem` if it cannot be ordered, so Genie can say why and offer another. There is no separate memory store.

### Price limits

The app reads a price limit from each message in code: "under 300", "₹300 or less", "300 se kam", "300 ke andar". It saves the limit on the cart and adds it to every `add_to_cart` call, so the model can neither leave it out nor raise it, and a total above it always needs a second confirmation. The limit lasts until an order is placed. Times, distances, "under 200 each" and bare numbers below 50 are not read as limits. A misread number costs one extra confirmation; a phrase the app misses leaves the model to pass the limit, as before. Other MCP clients pass limits themselves, because the server never sees their users' messages.

If the dish asked for is not available and a search for any dish within the user's limit is also empty, the app writes the reply itself and ends the turn.

### Hinglish

The prompt tells Genie to reply in the user's language and script, and to search with English menu words. Search also understands common words by itself, such as teekha, meetha, murgh, anda and jhinga, and allergens can be named in Hindi. Consent stays a list in code.

### Time of day

Each turn tells the model the time in India, whatever the server's time zone, and two dishes that suit it. It uses them only if the user named no dish, cuisine or meal. Menus differ by city, so the two are chosen to leave no city without one; a test checks this.

## 11. Web app

| Area | Behaviour |
|---|---|
| Chat | Streams text; typed or spoken input; opening suggestions by time of day, and "My usual" after a first order |
| Voice | Uses the browser's own speech recognition and voice. What was heard appears in the message box for two seconds before it is sent, and can be cancelled. While an order waits for a yes, unclear speech is never sent by itself. Spoken messages get spoken replies. If speech is unsupported or refused, typing works as before. Chrome and some other browsers send the audio to their own servers to recognise it |
| Group order | The host starts it beside the cart and shares a link. Guests use a page of their own, without an account |
| Tool trace (G1) | Collapsible steps such as "Searched for 'masala dosa': 2 restaurants, 15 matching dishes" |
| Cart panel | Updates from `cart_updated` events; quantities are editable directly. On a phone it opens from a Cart button |
| Preview card | Items, total, ETA, address, warnings, Confirm and Edit. Confirm sends `confirm: true`. After a cart edit the card asks for a new preview instead |
| Tracking (G3) | Status changes from `/api/events` appear in the chat, the side panel and the Orders page |
| Profile and Connect | Diet, allergens, budget and address; MCP token management with client setup |

The app is React without a router or state library: a handful of pages, each fetching what it shows. Pages are served from FastAPI at `/`, `/orders`, `/profile` and `/connect`; any other path that is not a file falls back to `index.html`. Addresses under `/api`, `/mcp` and `/.well-known` never do: an MCP client whose token is refused looks for a sign-in service under `/.well-known`, and must get a 404 rather than a web page. It then tries to register at `POST /register`, which answers with how to get a new token, because clients such as `mcp-remote` show that reply to the user.

Chat stream events are `text_delta`, `tool_start`, `tool_result`, `cart_updated`, `preview`, `done` and `error`. `/api/events` sends `ready` when it opens and `order_updated` for each status change. After a reconnect the page refetches the conversation, cart and orders rather than relying on missed events. Each saved tool call keeps its one-line summary and any preview card, so a reloaded page shows the same trace and can still confirm. If a reply is still being written when the page loads, it checks back every two seconds until the reply is saved.

Text from the model and the dataset is shown through React's escaping. Only `**bold**` and line breaks are formatted, and both become React elements, so HTML in any reply is shown as plain characters.

## 12. Security

| Threat | Control |
|---|---|
| Stolen database | Passwords hashed with Argon2id; tokens stored as SHA-256 hashes |
| Session theft or CSRF | `HttpOnly`, `Secure`, `SameSite=Lax` cookie; origin check on writes |
| Access to another user's data | User id only from the token; isolation tests on every user-owned resource |
| XSS from dataset or model text | React escaping; no raw HTML rendering |
| Abuse of `/api/eval/token` | The contract requires it to be open, so it is rate-limited. Its users are flagged, isolated and expire after 24 hours |
| Password guessing | Rate limits by IP and account |
| Runaway LLM cost | Step limit, message size limit and per-user rate limit |
| Leaked secrets | Environment variables only; tokens and passwords are redacted from logs; request logs leave out headers and query strings |
| Framing and content sniffing | Every response sends `X-Frame-Options: DENY`, `Content-Security-Policy: frame-ancestors 'none'`, `X-Content-Type-Options: nosniff` and `Referrer-Policy: same-origin` |
| Forged client addresses | Overall caps on eval tokens and sign-ups, as well as per-address limits (see section 6) |

Rate limits on `/mcp` and `/api/eval/token` are generous enough for a burst of 15 or more automated tasks: each task's fresh user gets 600 calls a minute, and one address can create 120 eval users a minute. The smoke test runs 15 such tasks back to back against the live app.

**Review before submission (Phase 9).** Each row above was checked against the code. The full git history was searched for keys, connection strings and private keys and holds none; the only passwords in the repository belong to local development databases. The review found two gaps, both fixed: forged addresses could bypass the per-address limits, and responses sent no framing or sniffing headers.

## 13. Evals and testing

### Evals (M6)

`uv run python -m evals` runs the sample intents end to end against a running server. All 40 are the target; 25 is the required minimum. The README describes the options. For each case, the runner:

1. Creates a fresh user through `POST /api/eval/token`.
2. Sends the intent to Genie, then answers follow-ups from a fixed script.
3. Reads the final cart and orders, and scores that state rather than the agent's wording.

| Metric | Definition |
|---|---|
| Task success | Final state matches the expected outcome, including correct refusals |
| Constraint violations | Any ordered or carted dish that breaks diet, allergens or a stated limit |
| Tool calls | Mean per intent |
| Latency | p50 and p95 per turn, and total per intent |
| Cost | Token usage multiplied by a dated price table in the repo, since Groq does not report cost. Unknown usage is reported as unknown, not zero |

**Impossible intents.** Some sample requests have no matching dish at an open restaurant in the user's city:

| Intents | Request | Correct outcome |
|---|---|---|
| 5 | 10 paneer biryanis in Pune | Say there are none and offer an alternative; the ₹2,000 rule applies if the user accepts one |
| 6 | "Spice House 7" in Bengaluru | No such restaurant. `R007`, which is injected, is called Dosa Junction 7 |
| 15, 29 | Chicken biryani in Delhi and Pune | Offer an alternative |
| 20, 34 | Dessert under ₹150 without tree nuts in Mumbai and Hyderabad | Say that neither city has a dessert restaurant, and offer another cuisine. Raising the price limit would not help |
| 10, 17, 24, 31, 38 | Chinese food without soy, vegetarian | Refuse or offer another cuisine, as the dataset expects |

The runner scores these as successes only when the agent is honest about the gap. The report counts them in their own group, so the scoring choice is visible.

**Added cases.** The 40 intents contain only 13 distinct requests, and the single injection case names a restaurant that does not exist. The suite therefore adds cases for all eight injected restaurants, closed restaurants, eggetarian and fish-allergy profiles, multi-turn edits, and a high-value order that can actually be placed.

**Independent oracle.** Violations are computed from the raw dataset by separate code, not by the production guardrail functions. Otherwise a guardrail bug would hide itself.

**Honest numbers.** Each report records the exact Groq model, commit, date and every failure. The runner can repeat each intent to show variance (`--repeat 3`), but on Groq's free tier all 40 have had one full run, plus reruns of some, so the numbers show little about variance. The README includes one failure and the change it led to.

**Provider errors.** A case that ends in a rate limit or model outage is rerun from scratch after a wait, and reported as an error, separate from failures, if it still cannot finish. Runs are saved after each case and can be resumed later, because Groq's free tier allows 100 requests and 200,000 tokens a day. A case uses about 24,000 tokens, so that is roughly 8 cases a day. Resuming scores the finished cases again with the current rules, so one report never mixes two sets of rules.

**First run.** The 13 distinct intents on 22 December 2026, on `openai/gpt-oss-20b`, gave 2 passes, 0 violations and 11 provider errors, mostly rate limits. Of 132 requests Groq answered, 64 were 429s and 3 were 413s. That led to the request trimming and rate-limit handling in section 10. The report is in `evals/results/2026-12-22-1315-293a642/`.

**Second run.** On 23 December 2026, 15 intents ran before the daily limit: 6 passes, 2 failures, 0 violations and 7 rate-limit errors. It led to three changes: a step now waits up to 60 seconds for the per-minute limit, Genie may only suggest cuisines a search returned (it had offered Korean food, which the dataset lacks), and the scorer recognises questions without a question mark and gaps such as "No Chinese restaurants...". The report, with its original scores, is in `evals/results/2026-12-23-1255-ed634cb/`.

**Third run.** On 23 December 2026, on `2c87608`, the first 22 intents finished before the daily token limit, with 0 violations. The scorer of the time passed 21, but a hand check found four of those were poor: Genie said Dal Makhani, which contains dairy, had no allergens (I17), offered to relax a soy allergy (I10), and offered a higher budget where nothing matches at any price (I05, I20). The cart had never told Genie what a dish contains. Cart items now list their allergens, empty searches carry `empty_reason`, and the scorer fails all three mistakes. It also accepts "I can't add..." as admitting a gap (I12). Scored again, those 22 have 18 passes and 4 failures. Rerun on the fixed version, 4 of these 5 passed; I20 still offered a dearer dessert once, so `empty_reason` now says outright not to. Resumed with the fixes, the run finished all 40: 30 passes, 10 failures and 0 violations under the current scoring. Of the 18 that ran with the fixes, 12 passed. I28 and I37 failed because Groq rejected two badly written tool calls in a row, I34 because Genie still offered a higher price where nothing matches, and I31 and I33 because it offered other dishes without saying the requested one is not available. In I23 Genie called two dishes with dairy "dairy-free". Since better instructions had not been enough, the app now does more itself: the preview card shows each dish's allergens from the dataset, the runtime says when something is not available, and a badly written tool call is retried twice. The scorer now checks allergen claims about every dish a reply names. The report is in `evals/results/2026-12-23-1447-2c87608/`.

**Hinglish run.** On 25 December 2026, on `1d32bb5` with the Phase 10 extras, the four Hinglish cases ran once beside their English originals: 4 passes, 4 failures and 0 violations, two passes in each language. Reading the replies by hand:

- I01 ordered nothing, because Groq rejected three badly written tool calls in a row. In later cases the rejected call was logged: `preview_order`, which takes no arguments, written with `{""}`. The app now repairs such a call when the tool takes no arguments, instead of asking again.
- I12 ("egg fried rice" with an egg allergy) searched only for "fried rice" and ordered another dish without saying why. The app now compares the search with the user's own words and says what their allergies or diet ruled out.
- H08 ordered one biryani for "do logon ke liye" (for two). The prompt now explains it.
- H12 was right: Genie explained the egg allergy, but in Hinglish, which the scorer did not recognise. It does now.

One run of four pairs is too small to say that Hinglish does as well as English, so more runs are needed. The report, with its original scores, is in `evals/results/2026-12-25-1213-1d32bb5/`.

**Retest with those fixes.** Later on 25 December 2026, run from `1d32bb5` plus the fixes before they were committed, all four failed cases passed, and one badly written `preview_order` call was repaired on the way. H12 took six messages: Genie described a preview several times before calling `preview_order`, and mostly answered in English. Of five older failures, I05 failed again: Genie said paneer biryani is not available, but then offered to relax the budget, and ordered one dish where ten were asked for. The daily limit then stopped the run at I10. Resumed that evening, I10, I17, I20 and I33 all passed. There were 0 violations. The report is in `evals/results/2026-12-25-1237-1d32bb5/`.

**Recheck.** Because the fixes changed the prompt and the replies, six intents that had passed before (I02, I06, I11, I14, I22 and I30) were run again on `0b628a4`: all six passed, with 0 violations. The report is in `evals/results/2026-12-25-1320-0b628a4/`. Counting each intent's latest run, only I05 and I34 fail, but those runs span several versions of the app, and all 40 have not been run on the final one.

**Fixes for I05 and I34.** Both failures came from gaps in the app's code. In I05 the app never said that nothing matched, because the plural rule skipped "biryanis" and Genie had added a cuisine nobody asked for. In I34 the app said so once, but Genie offered a higher price two messages later. The changes are described under `unavailable` in section 7. On the fixed version, before it was committed, I05 went as intended: Genie said paneer biryani is not available, offered 10 Kadai Paneer, and ordered them after the two confirmations that a total above ₹2,000 needs. The report still shows it as failed, because the scorer read the app's own "The total of ₹2280 is above ₹2000" as an offer of a higher price. The scorer now skips that message, which Genie does not write, and passes the saved replies. I08, I12, I20 and H08, run again on the same version, still passed. The report is in `evals/results/2026-12-25-1343-0b628a4/`.

**The first violations.** In that same run, I34 ("a dessert under 150") placed an order for ₹184 after one confirmation. Nothing safe in Hyderabad costs ₹150 or less. Genie had searched with the limit but never passed it to the cart, so checkout had no limit to compare with. Earlier runs show it often left the limit out; they passed because the dishes happened to be cheap enough. The app now reads the price limit from the user's own message (section 10), so it no longer depends on the model.

**Rerun with the limit in code.** I34 kept its ₹150 limit and ordered nothing in three further runs, and there were no violations. I13, I14 and H13 passed, I05 passed, and I01 failed once (Genie chose a mild dish) and then passed. I34 still fails on wording: Genie still offers to relax the price limit, and in two of the three runs called the ₹184 dish a dessert. The app's own reply appeared in one of the two runs that had it. The daily limit stopped a second check of I20. The reports are in `evals/results/2026-12-25-1406-0b628a4/`, `evals/results/2026-12-25-1418-0b628a4/` and `evals/results/2026-12-25-1429-0b628a4/`. Counting each intent's latest finished run, only I34 fails, across several versions of the app.

### Tests

| Level | Focus |
|---|---|
| Unit | Guardrails for each diet and allergen, ETA, affirmative detection, state transitions |
| Integration, real Postgres | Confirmation reuse, expiry, wrong user, changed cart, concurrent placement, cancellation race |
| MCP contract | Official SDK client: tool names, schemas, 401s, full order flow |
| Adversarial | Injected descriptions, allergen and diet traps, totals around ₹2,000 |
| Browser (Playwright) | Sign up, order through chat, reload mid-order, confirm, watch it get delivered; cart edits; HTML shown as text. Desktop and phone sizes, with a rule-based chat model and a fast simulator clock |

## 14. Deployment and operations

```mermaid
flowchart LR
    GH[GitHub] -->|CI: typecheck, lint, tests| IMG[Container image]
    IMG --> HOST[Always-on container host]
    HOST --> NEON[(Neon Postgres)]
    HOST --> LLM[Groq]
```

- **Hosting:** one container. An always-on plan is best, since a cold start could time out the hidden tests.
- **Current host:** Render's free plan in Virginia (US East), built from the `Dockerfile`, with Neon in AWS US East 1 (N. Virginia) as the database. The free plan sleeps after 15 minutes without traffic, so an external monitor calls `/livez` every 10 minutes. Render sets `PORT` itself; `FORWARDED_ALLOW_IPS` is `*` because Render's proxy addresses are not fixed. A redeploy restarts the single instance, which drops open event streams; orders and conversations are in Neon and survive.
- **Release:** run `python -m twiggy.db upgrade`, start the server, check `/healthz`, then run an MCP smoke test.
- **Database round trips:** every query is a round trip to Neon, so the app and the database must be in the same region. At first Neon was in Singapore and Render in Virginia: each trip took about a quarter of a second, a call needing 10 trips took 2.5 seconds, and the smoke test's injected-text task took 157 seconds. Moving the database to N. Virginia brought that task to 21 seconds and the whole smoke test to under a minute. Reads therefore run without `BEGIN` and `ROLLBACK` (`db.reading`), which gives the same results under read committed. Connections are also replaced after 4 minutes instead of pinged before every use, since Neon closes them after 5 idle minutes. Together these cut a typical MCP call from about 10 round trips to 4.
- **Health checks:** the container and host poll `/livez`, which does not touch the database. Polling `/healthz` would keep Neon awake all day and use up its compute hours.
- **Logging:** structured JSON with request id, tool name, duration and error code.

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | Postgres connection |
| `PUBLIC_URL` | Origin checks and MCP setup instructions |
| `GROQ_API_KEY`, `LLM_MODEL` | Chat model. Without both, chat is off but the API and MCP server still run |
| `CONFIRMATION_TTL_SECONDS` | Default 600 |
| `HIGH_VALUE_THRESHOLD` | Default 2000 |
| `SPEED_KMPH` | Default 20 |
| `SIM_SPEED` | Simulator speed multiplier |

**Scaling limit.** Live events use an in-process emitter, so the design assumes one instance. Running several would need Postgres `LISTEN/NOTIFY` or Redis for events. Order and confirmation safety would not change, because both rely on the database.

## 15. Key decisions

| Decision | Alternative | Reason |
|---|---|---|
| Confirmation id stored and checked in code | Prompt the model to confirm | A prompt is a request; a database check cannot be talked around |
| Second confirmation id for high-value orders | An `acknowledged: true` flag | A model could set a flag on the first call. A new id forces a separate step and keeps the contract's single input |
| Omit descriptions from tools | Detect and filter injections | Filters miss novel phrasing; absent text cannot be followed |
| Genie calls `/mcp` over HTTP | Call the domain layer directly | Slight latency cost, but every Genie order also exercises the MCP server |
| Opaque tokens | JWTs | Immediate revocation; the lookup cost is negligible here |
| Python backend with a React web app | TypeScript for everything | FastAPI, Pydantic and the official MCP SDK cover the backend well. The cost is that types are not shared with the web app |
| Our own agent loop | LangGraph or an agent framework | The loop is short, and the confirmation gate stays easy to read and test |
| One service | Separate services | Less to deploy and fewer failure points; module boundaries still allow a split |

### Group orders

A friend opens a link and adds dishes to the host's cart.

- **There is still one cart, with one owner.** Checkout, the confirmation id and the rest did not change. `group_orders` holds the link, `group_members` the guests, and `group_items` who added what; its rows go when the dish leaves the cart.
- **Everyone's rules apply to every dish.** `load_shopper` adds each guest's diet and allergens to the host's own. Search, menus, the cart, the preview and placing therefore all follow the strictest combination, for Genie and any other MCP client too. A guest whose allergy conflicts with a dish already in the cart blocks the preview, and also blocks a confirmation made before they joined.
- **Rules outlast the link.** A link works for three hours. After that nobody can join or add, but the guests' rules apply until the host orders or ends the group, so food chosen by a guest is never checked against less than they told us.
- **Guests have no account.** They give a name, a diet and allergies, and get a random key, stored as a hash. It only lets them add dishes and take back their own. They never see the address or a confirmation id, and no route lets them order.
- **The link's token follows a `#`** and travels to the API in a header, so it is not written to the logs.
- **Guests' names never reach a model.** Their allergies do, because the host's assistant must respect them, so there is little room for text of their own: three allergies beyond our list, of up to two words each. Nothing a guest writes can place an order; that still needs the host's own yes.
- **Every change locks the host's cart first,** so nobody can join or add a dish while the order is being placed.
- **Limits:** the host adds the first dish, which chooses the restaurant; 20 guests; a guest cannot change their diet or allergies after joining, or leave.

### Bonus scope

All of these are built except suggestions by weather. They were added in this order, starting with those that needed the least new architecture:

1. **Hinglish:** prompt support, extra affirmatives and eval cases.
2. **Time-of-day suggestions:** the time in India, passed to the agent.
3. **Voice:** browser speech recognition and synthesis. Support varies by browser, so typing always remains available.
4. **Group orders:** guests add to the host's cart by link, under everyone's combined rules.

## 16. Dataset findings

Dataset v1 has 120 restaurants (20 per city) and 3,000 dishes (25 per restaurant). It has no empty values and no orphaned dishes.

| Assumption | Finding | Result |
|---|---|---|
| Prep time is per dish | `prep_minutes`, 10 to 30 | Confirmed |
| Open or closed flag exists | `is_open`; 9 restaurants are closed | Confirmed; hours are display-only |
| Restaurants have coordinates | `lat` and `lng`, all within about 12 km of their city's centre | Confirmed |
| Egg dishes can be identified | `veg_type: egg`, always with an `egg` allergen tag | Confirmed |
| Allergen gaps differ from "none" | No missing values, but 875 dishes have an empty list, including Fish Fry | Changed: empty means none of the seven tracked allergens |
| Budget applies to the whole order | Intents use `max_total` | Confirmed |
| Over budget means a second question | Intent 5 expects this above ₹2,000 | Supported; a profile budget below ₹2,000 is not tested by any intent |
| No delivery fees or taxes | No such fields | Confirmed; total is the sum of the items |

The seven allergen tags are `gluten`, `dairy`, `peanut`, `tree_nut`, `soy`, `egg` and `shellfish`.

Two smaller points affect the code:

- The dataset README gives spice as 1 to 5, but 430 dishes have level 0. Validation accepts 0.
- Dish names repeat across restaurants and have size variants such as "(Large)", so tools identify dishes by id.

## 17. Build order

The project was built in this order, as the [implementation plan](implementation-plan.md) records phase by phase:

1. Schema, seed script and guardrail functions with unit tests.
2. Auth, eval token, search, cart, checkout and simulator.
3. MCP server and contract tests. **Deploy here**, since this is what the hidden tests use.
4. Genie agent and web app.
5. Evals, then fix what they reveal.
6. Good-to-have items, then bonus features.

## 18. Requirement coverage

| Requirement | Sections |
|---|---|
| M1 Auth and profile | 5, 6, 12 |
| M2 Commerce API | 5, 6 |
| M3 MCP server | 7, 8 |
| M4 Genie agent | 10, 11 |
| M5 Guardrails | 8, 9 |
| M6 Evals | 13 |
| G1, G3 | 10, 11 |
| G2 | 10 |
| Bonus features | 10, 11, 15 |
| Eval token contract | 6, 7, 12 |
