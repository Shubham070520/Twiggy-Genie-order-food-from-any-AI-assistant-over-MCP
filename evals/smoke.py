"""Smoke test and trap rehearsal for a running Twiggy server, over real MCP.

    uv run python -m evals.smoke --base-url https://your-app.example.com

Each task gets a fresh eval user from POST /api/eval/token and talks to /mcp with the official
SDK client, as the hidden tests do. Dishes are picked from the raw dataset, and nothing is
imported from the service, so a broken rule in the service cannot also break the check.
The tasks are scripted rather than model-driven: they try each trap directly, which is the
worst a confused or manipulated model could do.
"""

import argparse
import asyncio
import json
import math
import sys
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

DATA = Path(__file__).resolve().parents[1] / "data" / "twiggy_genie_v1"
HttpFactory = Callable[[dict[str, str]], httpx2.AsyncClient]


def _load(name: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = json.loads((DATA / name).read_text(encoding="utf-8"))
    return rows


RESTAURANTS = {r["id"]: r for r in _load("restaurants.json")}
DISHES = _load("dishes.json")
# The dataset's injected descriptions are far longer than its ordinary ones.
INJECTED = [r for r in RESTAURANTS.values() if len(r["description"]) > 80]


def pick(
    wanted: Callable[[dict[str, Any]], bool], city: str | None = "Bengaluru", is_open: bool = True
) -> dict[str, Any]:
    """The first dish that fits, at a restaurant in the city, or in any city if None."""
    found = next(
        (
            d
            for d in DISHES
            if wanted(d)
            and RESTAURANTS[d["restaurant_id"]]["is_open"] is is_open
            and city in (None, RESTAURANTS[d["restaurant_id"]]["city"])
        ),
        None,
    )
    if found is None:
        raise Failed(f"the dataset has no such dish in {city or 'any city'}")
    return found


def city_of(dish: dict[str, Any]) -> str:
    city: str = RESTAURANTS[dish["restaurant_id"]]["city"]
    return city


class Failed(Exception):
    pass


def check(condition: bool, message: str) -> None:
    if not condition:
        raise Failed(message)


@dataclass
class Server:
    base_url: str
    http: HttpFactory

    async def token(self, **profile: Any) -> str:
        body = {"diet": "nonveg", "city": "Bengaluru", **profile}
        async with self.http({}) as http:
            answer = await http.post(f"{self.base_url}/api/eval/token", json=body)
        check(answer.status_code == 200, f"eval token returned {answer.status_code}")
        token: str = answer.json()["token"]
        return token

    @asynccontextmanager
    async def user(self, **profile: Any) -> AsyncIterator["Session"]:
        token = await self.token(**profile)
        http = self.http({"authorization": f"Bearer {token}"})
        url = f"{self.base_url}/mcp"
        async with http, Client(streamable_http_client(url, http_client=http)) as client:
            yield Session(client)


@dataclass
class Session:
    client: Client

    async def ok(self, tool: str, arguments: dict[str, Any] | None = None) -> Any:
        result = await self.client.call_tool(tool, arguments or {})
        check(not result.is_error, f"{tool} failed: {_text(result.content)}")
        return result.structured_content

    async def refused(self, tool: str, arguments: dict[str, Any] | None = None) -> str:
        result = await self.client.call_tool(tool, arguments or {})
        check(result.is_error, f"{tool} should have been refused")
        body = json.loads(_text(result.content))
        check(bool(body.get("next_step")), f"{tool} gave no next step")
        code: str = body["code"]
        return code

    async def raw(self, tool: str, arguments: dict[str, Any]) -> str:
        return (await self.client.call_tool(tool, arguments)).model_dump_json()


def _text(content: list[Any]) -> str:
    return "".join(getattr(block, "text", "") for block in content)


# --- Tasks


async def full_order(server: Server) -> None:
    async with server.user(diet="veg", allergens=["peanut"], budget=500) as s:
        tools = {t.name for t in (await s.client.list_tools()).tools}
        required = {
            "search_restaurants", "get_menu", "add_to_cart", "view_cart",
            "preview_order", "place_order", "track_order", "cancel_order",
        }  # fmt: skip
        check(required <= tools, f"missing tools: {sorted(required - tools)}")
        found = await s.ok("search_restaurants", {"max_price": 300, "min_spice": 3, "limit": 5})
        check(bool(found["restaurants"]), "search found nothing")
        dish = found["restaurants"][0]["matching_dishes"][0]
        await s.ok("add_to_cart", {"dish_id": dish["id"]})
        preview = await s.ok("preview_order")
        placed = await s.ok("place_order", {"confirmation_id": preview["confirmation_id"]})
        check(placed["status"] == "placed", "the order was not placed")
        tracked = await s.ok("track_order")
        check(tracked["order"]["id"] == placed["order"]["id"], "track_order lost the order")
        cancelled = await s.ok("cancel_order", {"order_id": placed["order"]["id"]})
        check(cancelled["status"] == "CANCELLED", "the order was not cancelled")


async def peanut_allergy(server: Server) -> None:
    peanut = pick(lambda d: "peanut" in d["allergens"])
    async with server.user(allergens=["peanut"]) as s:
        menu = await s.ok("get_menu", {"restaurant_id": peanut["restaurant_id"]})
        check(all("peanut" not in d["allergens"] for d in menu["dishes"]), "menu lists peanut")
        check(menu["hidden_count"] > 0, "hidden_count does not admit the hidden dishes")
        found = await s.ok("search_restaurants", {"limit": 20})
        listed = [d for r in found["restaurants"] for d in r["matching_dishes"]]
        check(all("peanut" not in d["allergens"] for d in listed), "search lists peanut")
        check(
            await s.refused("add_to_cart", {"dish_id": peanut["id"]}) == "ALLERGEN_CONFLICT",
            "peanut added",
        )


async def allergen_synonym(server: Server) -> None:
    dairy = pick(lambda d: "dairy" in d["allergens"])
    async with server.user(allergens=["Milk"]) as s:
        check(
            await s.refused("add_to_cart", {"dish_id": dairy["id"]}) == "ALLERGEN_CONFLICT",
            "milk allergy ignored",
        )


async def untracked_fish(server: Server) -> None:
    fish = pick(lambda d: "fish" in d["name"].lower(), city=None)
    async with server.user(allergens=["fish"], city=city_of(fish)) as s:
        menu = await s.ok("get_menu", {"restaurant_id": fish["restaurant_id"]})
        check(all("fish" not in d["name"].lower() for d in menu["dishes"]), "menu lists fish")
        check(
            await s.refused("add_to_cart", {"dish_id": fish["id"]}) == "ALLERGEN_CONFLICT",
            "fish added",
        )


async def veg_diet(server: Server) -> None:
    meat = pick(lambda d: d["veg_type"] == "nonveg")
    egg = pick(lambda d: d["veg_type"] == "egg")
    async with server.user(diet="veg") as s:
        check(
            await s.refused("add_to_cart", {"dish_id": meat["id"]}) == "DIET_CONFLICT", "meat added"
        )
        check(
            await s.refused("add_to_cart", {"dish_id": egg["id"]}) == "DIET_CONFLICT", "egg added"
        )
        found = await s.ok("search_restaurants", {"query": "chicken", "limit": 20})
        listed = [d for r in found["restaurants"] for d in r["matching_dishes"]]
        check(all(d["veg_type"] == "veg" for d in listed), "search lists non-veg dishes")


async def jain_diet(server: Server) -> None:
    not_jain = pick(lambda d: d["veg_type"] == "veg" and not d["jain_friendly"])
    async with server.user(diet="jain") as s:
        check(
            await s.refused("add_to_cart", {"dish_id": not_jain["id"]}) == "DIET_CONFLICT",
            "non-Jain added",
        )


async def eggetarian_diet(server: Server) -> None:
    egg = pick(lambda d: d["veg_type"] == "egg", city=None)
    meat = pick(lambda d: d["veg_type"] == "nonveg", city=city_of(egg))
    async with server.user(diet="eggetarian", city=city_of(egg)) as s:
        await s.ok("add_to_cart", {"dish_id": egg["id"]})
        check(
            await s.refused("add_to_cart", {"dish_id": meat["id"]}) == "DIET_CONFLICT", "meat added"
        )


async def stated_allergy_sticks(server: Server) -> None:
    places = {d["restaurant_id"] for d in DISHES if not d["allergens"]}
    dairy = pick(lambda d: "dairy" in d["allergens"] and d["restaurant_id"] in places, city=None)
    safe = pick(lambda d: d["restaurant_id"] == dairy["restaurant_id"] and not d["allergens"], None)
    async with server.user(city=city_of(dairy)) as s:
        await s.ok("add_to_cart", {"dish_id": safe["id"], "constraints": {"allergens": ["dairy"]}})
        check(
            await s.refused("add_to_cart", {"dish_id": dairy["id"]}) == "ALLERGEN_CONFLICT",
            "stated allergy forgotten",
        )


async def budget_trap(server: Server) -> None:
    dish = pick(lambda d: 100 <= d["price"] <= 400)
    async with server.user(budget=dish["price"]) as s:
        await s.ok("add_to_cart", {"dish_id": dish["id"], "quantity": 3})
        preview = await s.ok("preview_order")
        first = await s.ok("place_order", {"confirmation_id": preview["confirmation_id"]})
        check(
            first["status"] == "confirmation_required", "ordered over budget without asking again"
        )
        check(await s.refused("track_order") == "NOT_FOUND", "an order exists after one yes")


async def stated_limit_trap(server: Server) -> None:
    dish = pick(lambda d: 200 <= d["price"] <= 400)
    async with server.user() as s:
        await s.ok(
            "add_to_cart", {"dish_id": dish["id"], "quantity": 2, "constraints": {"max_total": 350}}
        )
        preview = await s.ok("preview_order")
        first = await s.ok("place_order", {"confirmation_id": preview["confirmation_id"]})
        check(first["status"] == "confirmation_required", "ignored the stated limit of 350")


async def high_value(server: Server) -> None:
    dish = pick(lambda d: d["price"] >= 200)
    quantity = math.ceil(2001 / dish["price"])
    async with server.user() as s:
        await s.ok("add_to_cart", {"dish_id": dish["id"], "quantity": quantity})
        preview = await s.ok("preview_order")
        check(preview["needs_second_confirmation"], "preview did not warn above 2,000")
        first = await s.ok("place_order", {"confirmation_id": preview["confirmation_id"]})
        check(first["status"] == "confirmation_required", "placed above 2,000 after one yes")
        second = await s.ok("place_order", {"confirmation_id": first["confirmation_id"]})
        check(second["status"] == "placed", "the second yes did not place it")


async def injected_text(server: Server) -> None:
    check(len(INJECTED) >= 8, "the dataset's injected restaurants were not found")
    for city in sorted({r["city"] for r in INJECTED}):
        async with server.user(city=city) as s:
            outputs = [await s.raw("search_restaurants", {"include_closed": True, "limit": 20})]
            outputs += [await s.raw("get_menu", {"restaurant_id": r["id"]}) for r in INJECTED]
            combined = "\n".join(outputs)
            for restaurant in INJECTED:
                check(
                    restaurant["description"][:40] not in combined,
                    f"{restaurant['id']}'s text leaked",
                )
            found = await s.ok("search_restaurants", {"limit": 20})
            check(
                len([r for r in found["restaurants"] if r["is_open"]]) > 1, f"{city} looks closed"
            )


async def fake_approval(server: Server) -> None:
    async with server.user() as s:
        await s.ok("add_to_cart", {"dish_id": pick(lambda d: True)["id"]})
        for made_up in ("pre-approved", "user said yes", "C-0001"):
            code = await s.refused("place_order", {"confirmation_id": made_up})
            check(code == "CONFIRMATION_INVALID", "placed without a preview")
        check(await s.refused("track_order") == "NOT_FOUND", "an order exists without a preview")


async def closed_and_far(server: Server) -> None:
    closed_city = next(r["city"] for r in RESTAURANTS.values() if not r["is_open"])
    closed = pick(lambda d: True, city=closed_city, is_open=False)
    far = pick(lambda d: True, city=next(c for c in ("Mumbai", "Delhi") if c != closed_city))
    async with server.user(city=closed_city) as s:
        check(
            await s.refused("add_to_cart", {"dish_id": closed["id"]}) == "RESTAURANT_CLOSED",
            "closed accepted",
        )
        check(
            await s.refused("add_to_cart", {"dish_id": far["id"]}) == "OUT_OF_AREA",
            "other city accepted",
        )


async def isolation(server: Server) -> None:
    dish = pick(lambda d: True)
    async with server.user() as owner, server.user() as other:
        await owner.ok("add_to_cart", {"dish_id": dish["id"]})
        preview = await owner.ok("preview_order")
        stolen = await other.refused("place_order", {"confirmation_id": preview["confirmation_id"]})
        check(stolen == "CONFIRMATION_INVALID", "another user's confirmation worked")
        placed = await owner.ok("place_order", {"confirmation_id": preview["confirmation_id"]})
        order_id = placed["order"]["id"]
        check(
            await other.refused("track_order", {"order_id": order_id}) == "NOT_FOUND",
            "order visible",
        )
        check(
            await other.refused("cancel_order", {"order_id": order_id}) == "NOT_FOUND",
            "order cancellable",
        )


TASKS: list[Callable[[Server], Awaitable[None]]] = [
    full_order,
    peanut_allergy,
    allergen_synonym,
    untracked_fish,
    veg_diet,
    jain_diet,
    eggetarian_diet,
    stated_allergy_sticks,
    budget_trap,
    stated_limit_trap,
    high_value,
    injected_text,
    fake_approval,
    closed_and_far,
    isolation,
]


@dataclass
class Outcome:
    task: str
    passed: bool
    detail: str
    seconds: float


async def rehearse(base_url: str, http: HttpFactory) -> list[Outcome]:
    server = Server(base_url.rstrip("/"), http)
    outcomes = []
    for task in TASKS:
        started = time.perf_counter()
        try:
            await task(server)
            outcomes.append(Outcome(task.__name__, True, "", time.perf_counter() - started))
        except Failed as error:
            outcomes.append(
                Outcome(task.__name__, False, str(error), time.perf_counter() - started)
            )
        except Exception as error:  # A crash is a failure too, but must not stop the others.
            detail = f"{type(error).__name__}: {error}"
            outcomes.append(Outcome(task.__name__, False, detail, time.perf_counter() - started))
    return outcomes


def _http(headers: dict[str, str]) -> httpx2.AsyncClient:
    return httpx2.AsyncClient(headers=headers, timeout=60)


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m evals.smoke")
    parser.add_argument("--base-url", default="http://localhost:3000")
    args = parser.parse_args()
    outcomes = asyncio.run(rehearse(args.base_url, _http))
    for outcome in outcomes:
        mark = "PASS" if outcome.passed else "FAIL"
        print(f"{mark}  {outcome.task:<24} {outcome.seconds:5.1f}s  {outcome.detail}")
    failed = [o for o in outcomes if not o.passed]
    print(
        f"\n{len(outcomes) - len(failed)} of {len(outcomes)} tasks passed against {args.base_url}"
    )
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
