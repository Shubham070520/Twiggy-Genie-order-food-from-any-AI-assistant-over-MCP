from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from tests.integration.api_client import build_app, client, eval_token, running
from tests.integration.shoppers import FIRST, PEANUT, SECOND


@pytest.fixture
async def app(seeded_database_url: str) -> AsyncIterator[FastAPI]:
    app = build_app(seeded_database_url)
    async with running(app):
        yield app


@pytest.fixture
async def assistant(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with client(app, await eval_token(app)) as assistant:
        yield assistant


async def ok(response: httpx.Response, status: int = 200) -> Any:
    assert response.status_code == status, response.text
    return response.json()


async def test_a_full_order_through_rest_alone(app: FastAPI) -> None:
    token = await eval_token(app, diet="veg", allergens=["peanut"], city="Bengaluru", budget=500)
    async with client(app, token) as assistant:
        found = await ok(
            await assistant.get(
                "/api/restaurants",
                params={"max_price": "300", "max_eta_minutes": "30", "min_spice": 3, "limit": 20},
            )
        )
        assert sum(r["matching_count"] for r in found["restaurants"]) == 6
        dish = found["restaurants"][0]["matching_dishes"][0]

        menu = await ok(
            await assistant.get(f"/api/restaurants/{found['restaurants'][0]['id']}/menu")
        )
        assert dish["id"] in {d["id"] for d in menu["dishes"]}
        assert "description" not in str(menu)

        await ok(
            await assistant.post(
                "/api/cart/items", json={"dish_id": dish["id"], "constraints": {"max_total": 300}}
            )
        )
        preview = await ok(await assistant.post("/api/orders/preview"))
        assert preview["total"] == dish["price"]
        assert preview["needs_second_confirmation"] is False

        placed = await ok(
            await assistant.post(
                "/api/orders", json={"confirmation_id": preview["confirmation_id"]}
            ),
            201,
        )
        order = placed["order"]
        tracked = await ok(await assistant.get(f"/api/orders/{order['id']}"))
        assert tracked["order"]["status"] == "PLACED"
        history = await ok(await assistant.get("/api/orders"))
        assert [o["id"] for o in history] == [order["id"]]
        cancelled = await ok(await assistant.post(f"/api/orders/{order['id']}/cancel"))
        assert cancelled["status"] == "CANCELLED"


async def test_cart_routes(assistant: httpx.AsyncClient) -> None:
    await ok(await assistant.post("/api/cart/items", json={"dish_id": FIRST.id, "quantity": 2}))
    await ok(await assistant.post("/api/cart/items", json={"dish_id": SECOND.id.lower()}))
    changed = await ok(await assistant.patch(f"/api/cart/items/{FIRST.id}", json={"quantity": 5}))
    assert {i["dish_id"]: i["quantity"] for i in changed["items"]} == {FIRST.id: 5, SECOND.id: 1}
    removed = await ok(await assistant.delete(f"/api/cart/items/{SECOND.id}"))
    assert [i["dish_id"] for i in removed["items"]] == [FIRST.id]
    assert (await ok(await assistant.delete("/api/cart/items")))["items"] == []


@pytest.mark.parametrize(
    ("body", "status", "code"),
    [
        ({"dish_id": "D0001", "quantity": 0}, 400, "BAD_REQUEST"),
        ({"dish_id": "D0001", "quantity": "2"}, 400, "BAD_REQUEST"),
        ({"dish_id": "D0001", "quantity": 1.5}, 400, "BAD_REQUEST"),
        ({"dish_id": "D9999"}, 404, "NOT_FOUND"),
        ({"dish_id": PEANUT.id}, 409, "ALLERGEN_CONFLICT"),
        ({"dish_id": "D0001", "constraints": {"diet": "vegan"}}, 400, "BAD_REQUEST"),
    ],
)
async def test_cart_errors_have_codes_and_next_steps(
    app: FastAPI, body: dict[str, Any], status: int, code: str
) -> None:
    async with client(app, await eval_token(app, allergens=["peanut"])) as assistant:
        response = await assistant.post("/api/cart/items", json=body)
    assert response.status_code == status
    assert response.json()["code"] == code
    if status != 400:
        assert response.json()["next_step"]


async def test_query_filters_are_read_and_checked(assistant: httpx.AsyncClient) -> None:
    response = await assistant.get(
        "/api/restaurants", params=[("exclude_allergens", "milk"), ("exclude_allergens", "eggs")]
    )
    assert (await ok(response))["applied_constraints"]["allergens"] == ["dairy", "egg"]
    bad = await assistant.get("/api/restaurants", params={"min_spice": 4, "max_spice": 2})
    assert bad.status_code == 400
    assert "min_spice must not be higher than max_spice" in bad.json()["message"]
    assert (await assistant.get("/api/restaurants", params={"limit": 0})).status_code == 400


async def test_a_second_confirmation_over_2000(app: FastAPI, assistant: httpx.AsyncClient) -> None:
    quantity = 2000 // FIRST.price + 1
    await ok(
        await assistant.post("/api/cart/items", json={"dish_id": FIRST.id, "quantity": quantity})
    )
    preview = await ok(await assistant.post("/api/orders/preview"))
    assert preview["needs_second_confirmation"] is True
    first = await ok(
        await assistant.post("/api/orders", json={"confirmation_id": preview["confirmation_id"]})
    )
    assert (first["status"], first["order"]) == ("confirmation_required", None)
    placed = await ok(
        await assistant.post("/api/orders", json={"confirmation_id": first["confirmation_id"]}),
        201,
    )
    assert placed["order"]["total"] == FIRST.price * quantity


# --- Isolation: another user's things look exactly like missing ones


async def test_users_cannot_reach_each_other(app: FastAPI) -> None:
    async with client(app, await eval_token(app)) as owner:
        await ok(await owner.post("/api/cart/items", json={"dish_id": FIRST.id}))
        preview = await ok(await owner.post("/api/orders/preview"))
        await ok(await owner.post("/api/cart/items", json={"dish_id": SECOND.id}))
        second = await ok(await owner.post("/api/orders/preview"))
        order = (
            await ok(
                await owner.post(
                    "/api/orders", json={"confirmation_id": second["confirmation_id"]}
                ),
                201,
            )
        )["order"]

        async with client(app, await eval_token(app)) as other:
            assert (await ok(await other.get("/api/cart")))["items"] == []
            assert await ok(await other.get("/api/orders")) == []
            for method, path in [
                ("GET", f"/api/orders/{order['id']}"),
                ("POST", f"/api/orders/{order['id']}/cancel"),
            ]:
                response = await other.request(method, path)
                assert (response.status_code, response.json()["code"]) == (404, "NOT_FOUND")
            await ok(await other.post("/api/cart/items", json={"dish_id": FIRST.id}))
            for confirmation in (preview["confirmation_id"], second["confirmation_id"]):
                response = await other.post("/api/orders", json={"confirmation_id": confirmation})
                assert response.json()["code"] == "CONFIRMATION_INVALID"
            # A user id in the body changes nothing.
            response = await other.post(
                "/api/cart/items", json={"dish_id": SECOND.id, "user_id": order["id"]}
            )
            assert {i["dish_id"] for i in (await ok(response))["items"]} == {FIRST.id, SECOND.id}

        tracked = await ok(await owner.get(f"/api/orders/{order['id']}"))
        assert tracked["order"]["status"] == "PLACED"


async def test_every_route_needs_a_token(app: FastAPI) -> None:
    routes = [
        ("GET", "/api/restaurants"),
        ("GET", "/api/restaurants/R001/menu"),
        ("GET", "/api/cart"),
        ("POST", "/api/cart/items"),
        ("PATCH", "/api/cart/items/D0001"),
        ("DELETE", "/api/cart/items/D0001"),
        ("DELETE", "/api/cart/items"),
        ("POST", "/api/orders/preview"),
        ("POST", "/api/orders"),
        ("GET", "/api/orders"),
        ("GET", "/api/orders/x"),
        ("POST", "/api/orders/x/cancel"),
        ("GET", "/api/profile"),
        ("PUT", "/api/profile"),
        ("GET", "/api/mcp-tokens"),
        ("POST", "/api/mcp-tokens"),
        ("DELETE", "/api/mcp-tokens"),
        ("POST", "/api/auth/logout"),
    ]
    async with client(app) as anyone:
        for method, path in routes:
            response = await anyone.request(method, path, json={})
            assert response.status_code == 401, (method, path)
