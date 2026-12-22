# Twiggy Genie

Order food from any AI assistant over MCP, or from Genie, Twiggy's own chat.

**Status:** early development. The project skeleton is in place; ordering is not built yet.

- [Problem statement](docs/problemStatement.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Implementation plan](docs/implementation-plan.md)
- [Edge cases](docs/edge-cases.md)

## Run it locally

You need [uv](https://docs.astral.sh/uv/), Node 24 and Docker.

1. Install packages and start the database:

   ```sh
   uv sync
   npm ci --prefix web
   cp .env.example .env
   docker compose up -d --wait
   ```

2. Create the tables and load the restaurants and dishes. Both commands are safe to repeat:

   ```sh
   uv run python -m twiggy.db upgrade
   uv run python -m twiggy.db seed
   ```

3. Start the server:

   ```sh
   uv run python -m twiggy --reload
   ```

4. In a second terminal, start the web app:

   ```sh
   npm run dev --prefix web
   ```

The web app runs at http://localhost:5173 and the server at http://localhost:3000. Check the server and database at http://localhost:3000/healthz. On a host, point frequent health checks at `/livez` instead, so they do not keep the database awake.

## Get a test token

`POST /api/eval/token` creates a fresh test user from a profile and returns a token. Send it as `Authorization: Bearer <token>`. It lasts 24 hours.

```sh
curl -s -X POST http://localhost:3000/api/eval/token \
  -H "content-type: application/json" \
  -d '{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}'
```

`diet` is `veg`, `jain`, `eggetarian` or `nonveg`. `allergens` and `budget` are optional. With the token you can search (`GET /api/restaurants`), fill the cart (`POST /api/cart/items`), preview (`POST /api/orders/preview`) and place an order (`POST /api/orders`). The interactive API docs are at http://localhost:3000/docs.

## Check your changes

| Command | Purpose |
|---|---|
| `uv run pytest` | Run the tests |
| `uv run ruff format` and `uv run ruff check` | Format and lint the Python code |
| `uv run mypy` and `uv run lint-imports` | Check types and module boundaries |
| `npm run lint --prefix web` and `npm run typecheck --prefix web` | Check the web app |
| `npm run build --prefix web` | Build the web app, which the server then serves |

After changing `src/twiggy/db/models.py`, create a migration with `uv run python -m twiggy.db revision "what changed"`, then read it before committing.

Tests that need Postgres are skipped unless `TEST_DATABASE_URL` is set. [.env.example](.env.example) shows the local value. They create their own temporary database and drop it afterwards.
