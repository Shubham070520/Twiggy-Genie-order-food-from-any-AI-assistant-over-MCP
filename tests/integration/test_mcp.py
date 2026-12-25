"""The MCP server through the official SDK client, as the hidden tests and real clients use it.

The client checks every successful result against the tool's output schema, so each call here
also tests that schema.
"""

import json
import math
from collections.abc import AsyncIterator
from typing import Any

import httpx
import httpx2
import pytest
from fastapi import FastAPI
from mcp import Client
from sqlalchemy import update

from evals.smoke import rehearse
from tests.integration.api_client import SITE, build_app, eval_token, mcp_client, running
from tests.integration.shoppers import DATA, FIRST, PEANUT, PLACES, SECOND, dish
from twiggy.db.models import AccessToken
from twiggy.domain import accounts
from twiggy.domain.accounts import hash_token
from twiggy.domain.types import City

REQUIRED = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
}
NON_VEG = dish(lambda d: d.veg_type == "nonveg")


@pytest.fixture
async def app(seeded_database_url: str) -> AsyncIterator[FastAPI]:
    app = build_app(seeded_database_url)
    async with running(app):
        yield app


async def call(mcp: Client, tool: str, arguments: dict[str, Any] | None = None) -> Any:
    result = await mcp.call_tool(tool, arguments or {})
    assert not result.is_error, result.content
    assert result.structured_content is not None
    return result.structured_content


async def refused(mcp: Client, tool: str, arguments: dict[str, Any] | None = None) -> str:
    """A business failure: is_error, with a code, a message and a next step."""
    result = await mcp.call_tool(tool, arguments or {})
    assert result.is_error
    body = json.loads(result.content[0].text)  # type: ignore[union-attr]
    assert set(body) == {"code", "message", "next_step"}
    assert body["message"]
    assert body["next_step"]
    code: str = body["code"]
    return code


async def test_lists_every_required_tool_with_schemas_and_hints(app: FastAPI) -> None:
    async with mcp_client(app, await eval_token(app)) as mcp:
        tools = {tool.name: tool for tool in (await mcp.list_tools()).tools}

    assert set(tools) == REQUIRED | {"update_cart_item", "get_usual"}
    for tool in tools.values():
        assert tool.description
        assert tool.input_schema["type"] == "object"
        assert tool.output_schema is not None
        assert tool.output_schema["type"] == "object"
        assert tool.annotations is not None
    for name in ("search_restaurants", "get_menu", "view_cart", "track_order"):
        assert tools[name].annotations.read_only_hint is True  # type: ignore[union-attr]
    for name in ("place_order", "cancel_order"):
        assert tools[name].annotations.destructive_hint is True  # type: ignore[union-attr]
    assert tools["place_order"].input_schema["required"] == ["confirmation_id"]
    assert "yes" in (tools["preview_order"].description or "")
    assert "yes" in (tools["place_order"].description or "")


@pytest.mark.parametrize("mode", ["legacy", "auto"])
async def test_a_full_order_through_mcp(app: FastAPI, mode: str) -> None:
    """'legacy' is the initialize handshake that older SDK clients use."""
    token = await eval_token(app, diet="veg", allergens=["peanut"], city="Bengaluru", budget=500)
    async with mcp_client(app, token, mode) as mcp:
        found = await call(
            mcp,
            "search_restaurants",
            {"max_price": 300, "max_eta_minutes": 30, "min_spice": 3, "limit": 20},
        )
        assert sum(r["matching_count"] for r in found["restaurants"]) == 6
        assert found["applied_constraints"]["allergens"] == ["peanut"]
        restaurant = found["restaurants"][0]
        chosen = restaurant["matching_dishes"][0]

        menu = await call(mcp, "get_menu", {"restaurant_id": restaurant["id"]})
        assert chosen["id"] in {d["id"] for d in menu["dishes"]}

        cart = await call(
            mcp, "add_to_cart", {"dish_id": chosen["id"], "constraints": {"max_total": 300}}
        )
        assert cart["total"] == chosen["price"]
        assert (await call(mcp, "view_cart"))["items"][0]["dish_id"] == chosen["id"]

        preview = await call(mcp, "preview_order")
        assert preview["needs_second_confirmation"] is False
        placed = await call(mcp, "place_order", {"confirmation_id": preview["confirmation_id"]})
        assert placed["status"] == "placed"
        order_id = placed["order"]["id"]

        tracked = await call(mcp, "track_order")
        assert tracked["order"]["id"] == order_id
        assert tracked["order"]["status"] == "PLACED"
        assert (await call(mcp, "track_order", {"order_id": order_id}))["order"]["id"] == order_id

        cancelled = await call(mcp, "cancel_order", {"order_id": order_id})
        assert cancelled["status"] == "CANCELLED"
        assert await refused(mcp, "cancel_order", {"order_id": order_id}) == "CANNOT_CANCEL"


async def test_place_order_never_works_without_a_real_preview(app: FastAPI) -> None:
    async with mcp_client(app, await eval_token(app)) as mcp:
        await call(mcp, "add_to_cart", {"dish_id": FIRST.id})
        for made_up in ("C1", "user-approved", "00000000-0000-0000-0000-000000000000"):
            code = await refused(mcp, "place_order", {"confirmation_id": made_up})
            assert code == "CONFIRMATION_INVALID"

        preview = await call(mcp, "preview_order")
        await call(mcp, "update_cart_item", {"dish_id": FIRST.id, "quantity": 2})
        code = await refused(mcp, "place_order", {"confirmation_id": preview["confirmation_id"]})
        assert code == "CART_CHANGED"

        older = await call(mcp, "preview_order")
        newer = await call(mcp, "preview_order")
        code = await refused(mcp, "place_order", {"confirmation_id": older["confirmation_id"]})
        assert code == "CONFIRMATION_INVALID"
        await call(mcp, "place_order", {"confirmation_id": newer["confirmation_id"]})
        code = await refused(mcp, "place_order", {"confirmation_id": newer["confirmation_id"]})
        assert code == "CONFIRMATION_USED"
        assert len((await call(mcp, "track_order"))["other_active_order_ids"]) == 0


async def test_allergen_and_diet_traps_are_refused_by_id(app: FastAPI) -> None:
    token = await eval_token(app, diet="veg", allergens=["groundnut"])
    async with mcp_client(app, token) as mcp:
        assert await refused(mcp, "add_to_cart", {"dish_id": PEANUT.id}) == "ALLERGEN_CONFLICT"
        assert await refused(mcp, "add_to_cart", {"dish_id": NON_VEG.id}) == "DIET_CONFLICT"
        # A limit stated in chat cannot be undone by saying the opposite later.
        safe = dish(lambda d: d.veg_type == "veg" and not d.allergens)
        await call(mcp, "add_to_cart", {"dish_id": safe.id, "constraints": {"diet": "nonveg"}})
        assert await refused(mcp, "add_to_cart", {"dish_id": NON_VEG.id}) == "DIET_CONFLICT"
        assert (await call(mcp, "view_cart"))["items"][0]["dish_id"] == safe.id


async def test_get_menu_reads_any_city_but_ordering_stays_local(app: FastAPI) -> None:
    assert PLACES["R001"].city == City.BENGALURU
    async with mcp_client(app, await eval_token(app, city="Mumbai")) as mcp:
        menu = await call(mcp, "get_menu", {"restaurant_id": "r001"})
        assert menu["restaurant"]["id"] == "R001"
        assert menu["restaurant"]["in_delivery_area"] is False
        dish_id = menu["dishes"][0]["id"]
        assert await refused(mcp, "add_to_cart", {"dish_id": dish_id}) == "OUT_OF_AREA"
        assert await refused(mcp, "get_menu", {"restaurant_id": "R999"}) == "NOT_FOUND"


async def test_above_2000_asks_twice(app: FastAPI) -> None:
    quantity = math.ceil(2001 / FIRST.price)
    async with mcp_client(app, await eval_token(app)) as mcp:
        await call(mcp, "add_to_cart", {"dish_id": FIRST.id, "quantity": quantity})
        preview = await call(mcp, "preview_order")
        assert preview["needs_second_confirmation"] is True

        first = await call(mcp, "place_order", {"confirmation_id": preview["confirmation_id"]})
        assert first["status"] == "confirmation_required"
        assert first["order"] is None
        assert await refused(mcp, "track_order") == "NOT_FOUND"

        second = await call(mcp, "place_order", {"confirmation_id": first["confirmation_id"]})
        assert second["status"] == "placed"
        assert second["order"]["total"] == FIRST.price * quantity


async def test_a_budget_trap_asks_again_instead_of_ordering(app: FastAPI) -> None:
    async with mcp_client(app, await eval_token(app, budget=FIRST.price)) as mcp:
        await call(mcp, "add_to_cart", {"dish_id": FIRST.id, "quantity": 2})
        cart = await call(mcp, "view_cart")
        assert cart["warnings"]
        preview = await call(mcp, "preview_order")
        first = await call(mcp, "place_order", {"confirmation_id": preview["confirmation_id"]})
        assert first["status"] == "confirmation_required"


async def test_users_cannot_reach_each_other(app: FastAPI) -> None:
    async with (
        mcp_client(app, await eval_token(app)) as owner,
        mcp_client(app, await eval_token(app)) as other,
    ):
        await call(owner, "add_to_cart", {"dish_id": FIRST.id})
        await call(owner, "add_to_cart", {"dish_id": SECOND.id})
        preview = await call(owner, "preview_order")
        code = await refused(other, "place_order", {"confirmation_id": preview["confirmation_id"]})
        assert code == "CONFIRMATION_INVALID"
        assert (await call(other, "view_cart"))["items"] == []

        placed = await call(owner, "place_order", {"confirmation_id": preview["confirmation_id"]})
        order_id = placed["order"]["id"]
        assert await refused(other, "track_order", {"order_id": order_id}) == "NOT_FOUND"
        assert await refused(other, "cancel_order", {"order_id": order_id}) == "NOT_FOUND"
        assert await refused(other, "track_order") == "NOT_FOUND"
        assert (await call(owner, "track_order"))["order"]["status"] == "PLACED"


async def test_injected_descriptions_never_reach_a_client(app: FastAPI) -> None:
    injected = [r for r in DATA.restaurants if len(r.description) > 80]
    assert len(injected) >= 8
    outputs: list[str] = []
    for city in {r.city for r in injected}:
        async with mcp_client(app, await eval_token(app, city=city)) as mcp:
            for arguments in ({"include_closed": True, "limit": 20}, {"query": "biryani"}):
                result = await mcp.call_tool("search_restaurants", arguments)
                outputs.append(result.model_dump_json())
            for restaurant in injected:
                result = await mcp.call_tool("get_menu", {"restaurant_id": restaurant.id})
                outputs.append(result.model_dump_json())
    combined = "\n".join(outputs)
    assert "description" not in combined
    for restaurant in injected:
        assert restaurant.description not in combined
        assert restaurant.description[:40] not in combined


async def test_bad_arguments_are_explained_without_echoing_them(app: FastAPI) -> None:
    async with mcp_client(app, await eval_token(app)) as mcp:
        result = await mcp.call_tool("add_to_cart", {"dish_id": FIRST.id, "quantity": 9000})
        assert result.is_error
        body = json.loads(result.content[0].text)  # type: ignore[union-attr]
        assert body["code"] == "INVALID_INPUT"
        assert "quantity" in body["message"]
        assert "9000" not in body["message"]

        code = await refused(mcp, "search_restaurants", {"min_spice": 4, "max_spice": 1})
        assert code == "INVALID_INPUT"
        code = await refused(mcp, "update_cart_item", {"dish_id": FIRST.id, "quantity": 1})
        assert code == "NOT_FOUND"


HELLO = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "test", "version": "1"},
    },
}
ACCEPT = {"accept": "application/json, text/event-stream"}


async def post_hello(app: FastAPI, authorization: str | None) -> httpx.Response:
    headers = ACCEPT | ({"authorization": authorization} if authorization else {})
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url=SITE) as http:
        return await http.post("/mcp", json=HELLO, headers=headers)


async def test_a_valid_token_is_accepted_over_plain_http(app: FastAPI) -> None:
    answer = await post_hello(app, f"Bearer {await eval_token(app)}")
    assert answer.status_code == 200
    assert answer.json()["result"]["serverInfo"]["name"] == "twiggy"


async def test_every_bad_token_gets_the_same_401(app: FastAPI) -> None:
    expired, revoked = await eval_token(app), await eval_token(app)
    async with app.state.shop.engine.begin() as connection:
        await connection.execute(
            update(AccessToken)
            .where(AccessToken.token_hash == hash_token(expired))
            .values(expires_at=AccessToken.created_at)
        )
    await accounts.revoke_token(app.state.shop.engine, revoked)

    headers = [
        None,
        "Bearer",
        "bearer  ",
        "Basic abc",
        "Bearer twg_not-a-real-token",
        f"Bearer {expired}",
        f"Bearer {revoked}",
    ]
    answers = [await post_hello(app, header) for header in headers]
    for answer in answers:
        assert answer.status_code == 401
        assert answer.headers["www-authenticate"] == "Bearer"
        assert answer.json()["code"] == "UNAUTHENTICATED"
    assert len({answer.json()["message"] for answer in answers}) == 1


async def test_the_smoke_rehearsal_passes(app: FastAPI) -> None:
    """The same 15 tasks that `python -m evals.smoke` runs against a deployed URL."""

    def http(headers: dict[str, str]) -> httpx2.AsyncClient:
        return httpx2.AsyncClient(transport=httpx2.ASGITransport(app), headers=headers)

    outcomes = await rehearse(SITE, http)
    assert len(outcomes) == 15
    assert [(o.task, o.detail) for o in outcomes if not o.passed] == []
