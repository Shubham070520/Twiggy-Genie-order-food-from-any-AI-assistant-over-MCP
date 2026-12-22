import asyncio
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from typing import Any
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import func, update

from tests.integration.api_client import SITE, browser, build_app, client, eval_token, running
from tests.integration.shoppers import run
from twiggy.api.limits import Limits, Rule
from twiggy.db.models import AccessToken
from twiggy.domain.accounts import hash_token
from twiggy.domain.types import Diet

PASSWORD = "correct horse battery"


@pytest.fixture
async def app(seeded_database_url: str) -> AsyncIterator[FastAPI]:
    app = build_app(seeded_database_url)
    async with running(app):
        yield app


def email() -> str:
    return f"user-{uuid4().hex[:10]}@example.com"


@asynccontextmanager
async def signed_up(app: FastAPI, address: str | None = None) -> AsyncIterator[httpx.AsyncClient]:
    async with browser(app) as web:
        response = await web.post(
            "/api/auth/signup", json={"email": address or email(), "password": PASSWORD}
        )
        assert response.status_code == 201, response.text
        yield web


def profile(**changes: Any) -> dict[str, Any]:
    return {"city": "Bengaluru", "diet": "veg", "allergens": ["Peanuts"], **changes}


# --- The eval token contract


async def test_the_eval_token_matches_the_contract(app: FastAPI) -> None:
    async with client(app) as anyone:
        response = await anyone.post(
            "/api/eval/token",
            json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500},
        )
    assert response.status_code == 200
    assert list(response.json()) == ["token"]
    async with client(app, response.json()["token"]) as assistant:
        account = (await assistant.get("/api/profile")).json()
    assert account["is_eval"] is True
    assert account["profile"]["diet"] == "veg"
    assert account["profile"]["allergens"] == ["peanut"]
    assert account["profile"]["default_budget"] == 500


@pytest.mark.parametrize(
    "body",
    [
        {"diet": "jain", "city": "Mumbai"},
        {"diet": "jain", "city": "Mumbai", "allergens": []},
        {"diet": "jain", "city": "Mumbai", "allergens": None, "budget": None},
        {"diet": "jain", "city": "Mumbai", "user_id": str(uuid4()), "surprise": True},
    ],
)
async def test_eval_01_and_auth_07_optional_and_extra_fields(
    app: FastAPI, body: dict[str, Any]
) -> None:
    async with client(app) as anyone:
        response = await anyone.post("/api/eval/token", json=body)
    assert response.status_code == 200, response.text


@pytest.mark.parametrize("diet", [*Diet, "Non-Veg", "VEGETARIAN"])
async def test_every_diet_is_accepted(app: FastAPI, diet: str) -> None:
    await eval_token(app, diet=diet)


@pytest.mark.parametrize(
    ("typed", "stored"),
    [("bengaluru", "Bengaluru"), ("Bangalore", "Bengaluru"), (" Mumbai ", "Mumbai")],
)
async def test_eval_02_city_spellings(app: FastAPI, typed: str, stored: str) -> None:
    async with client(app, await eval_token(app, city=typed)) as assistant:
        assert (await assistant.get("/api/profile")).json()["profile"]["city"] == stored


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"city": "Kolkata"}, "city (must be one of: Bengaluru"),
        ({"diet": "vegan"}, "diet (must be one of: veg"),
        ({"budget": 0}, "budget"),
        ({"budget": -5}, "budget"),
        ({"budget": "500"}, "budget"),
        ({"allergens": "peanut"}, "allergens"),
        ({"city": None}, "city"),
    ],
)
async def test_eval_03_06_invalid_profiles_are_explained(
    app: FastAPI, change: dict[str, Any], field: str
) -> None:
    async with client(app) as anyone:
        body = {"diet": "veg", "city": "Pune"} | change
        response = await anyone.post("/api/eval/token", json=body)
    assert response.status_code == 400
    assert field in response.json()["message"]
    assert "Kolkata" not in response.text
    assert "vegan" not in response.text


async def test_eval_04_07_every_call_makes_a_new_user(app: FastAPI) -> None:
    tokens = await asyncio.gather(*(eval_token(app) for _ in range(20)))
    assert len(set(tokens)) == 20
    async with client(app, tokens[0]) as first, client(app, tokens[1]) as second:
        await first.post("/api/cart/items", json={"dish_id": "D0001"})
        assert (await second.get("/api/cart")).json()["items"] == []


async def test_eval_tokens_are_rate_limited(seeded_database_url: str) -> None:
    app = build_app(seeded_database_url, Limits(eval_token=Rule(3, 60)))
    async with running(app), client(app) as anyone:
        for _ in range(3):
            await eval_token(app)
        response = await anyone.post("/api/eval/token", json={"diet": "veg", "city": "Pune"})
    assert response.status_code == 429
    assert int(response.headers["retry-after"]) > 0


async def test_eval_tokens_have_an_overall_cap_whatever_the_address(
    seeded_database_url: str,
) -> None:
    # Each request claims another address, as a client can behind a proxy that keeps its header.
    app = build_app(seeded_database_url, Limits(eval_token_overall=Rule(3, 60)))
    async with running(app), client(app) as anyone:
        for n in range(3):
            response = await anyone.post(
                "/api/eval/token",
                json={"diet": "veg", "city": "Pune"},
                headers={"x-forwarded-for": f"10.0.0.{n}"},
            )
            assert response.status_code == 200
        response = await anyone.post(
            "/api/eval/token",
            json={"diet": "veg", "city": "Pune"},
            headers={"x-forwarded-for": "10.0.0.99"},
        )
    assert response.status_code == 429


# --- Accounts


async def test_sign_up_log_out_and_log_in(app: FastAPI) -> None:
    address = email()
    async with signed_up(app, address) as web:
        account = (await web.get("/api/profile")).json()
        assert (account["email"], account["profile"]) == (address, None)
        assert (await web.post("/api/auth/logout")).status_code == 204
        assert (await web.get("/api/profile")).status_code == 401
        response = await web.post(
            "/api/auth/login", json={"email": address.upper(), "password": PASSWORD}
        )
        assert response.status_code == 200
        cookie = response.headers["set-cookie"].lower()
        assert all(part in cookie for part in ("httponly", "samesite=lax", "path=/"))
        assert (await web.get("/api/profile")).status_code == 200


async def test_auth_01_02_one_account_per_email(app: FastAPI) -> None:
    address = email()
    async with browser(app) as web:
        responses = await asyncio.gather(
            *(
                web.post("/api/auth/signup", json={"email": address, "password": PASSWORD})
                for _ in range(4)
            )
        )
        assert sorted(r.status_code for r in responses) == [201, 409, 409, 409]
        again = await web.post(
            "/api/auth/signup", json={"email": f"  {address.upper()} ", "password": PASSWORD}
        )
    assert again.status_code == 409
    assert again.json()["code"] == "EMAIL_TAKEN"


async def test_auth_03_wrong_details_get_one_answer(app: FastAPI) -> None:
    address = email()
    async with signed_up(app, address):
        pass
    async with browser(app) as web:
        unknown = await web.post("/api/auth/login", json={"email": email(), "password": PASSWORD})
        wrong = await web.post("/api/auth/login", json={"email": address, "password": "x" * 12})
    assert unknown.status_code == wrong.status_code == 401
    assert unknown.json()["message"] == wrong.json()["message"]


@pytest.mark.parametrize("password", ["short", "x" * 129, "x" * 1_000_000])
async def test_auth_04_passwords_are_limited_before_hashing(app: FastAPI, password: str) -> None:
    async with browser(app) as web:
        response = await web.post("/api/auth/signup", json={"email": email(), "password": password})
    assert response.status_code in {400, 413}


async def test_other_sites_cannot_sign_in_a_visitor(app: FastAPI) -> None:
    async with client(app) as other:
        response = await other.post(
            "/api/auth/signup",
            json={"email": email(), "password": PASSWORD},
            headers={"origin": "https://evil.example"},
        )
    assert response.status_code == 403


# --- Tokens


async def check_rejected(app: FastAPI, headers: Mapping[str, str | bytes]) -> httpx.Response:
    async with client(app) as anyone:
        # httpx needs every header as text or every header as bytes.
        raw = {k.encode(): v if isinstance(v, bytes) else v.encode() for k, v in headers.items()}
        response = await anyone.get("/api/cart", headers=raw)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    return response


async def test_auth_05_bad_tokens_all_look_the_same(app: FastAPI) -> None:
    expired, revoked = await eval_token(app), await eval_token(app)
    await run(
        app.state.shop.engine,
        update(AccessToken)
        .where(AccessToken.token_hash == hash_token(expired))
        .values(expires_at=func.now()),
    )
    await run(
        app.state.shop.engine,
        update(AccessToken)
        .where(AccessToken.token_hash == hash_token(revoked))
        .values(revoked_at=func.now()),
    )
    cases: list[dict[str, str | bytes]] = [
        {},
        {"authorization": "Bearer"},
        {"authorization": "Basic abc"},
        {"authorization": "Bearer made-up"},
        {"authorization": "Bearer t\u00e9st".encode()},
        {"authorization": f"Bearer {expired}"},
        {"authorization": f"Bearer {revoked}"},
    ]
    answers = [(await check_rejected(app, headers)).json()["message"] for headers in cases]
    assert len(set(answers)) == 1


async def test_auth_06_the_bearer_token_decides(app: FastAPI) -> None:
    bearer = await eval_token(app, city="Pune")
    async with signed_up(app) as web:
        await web.put("/api/profile", json=profile())
        response = await web.get("/api/profile", headers={"authorization": f"Bearer {bearer}"})
        assert response.json()["profile"]["city"] == "Pune"
        bad = await web.get("/api/profile", headers={"authorization": "Bearer made-up"})
        assert bad.status_code == 401


async def test_cookie_changes_need_our_origin(app: FastAPI) -> None:
    async with signed_up(app) as web:
        for origin in ["https://evil.example", "null"]:
            response = await web.put("/api/profile", json=profile(), headers={"origin": origin})
            assert response.status_code == 403
        del web.headers["origin"]
        assert (await web.put("/api/profile", json=profile())).status_code == 403
        assert (await web.get("/api/profile")).status_code == 200
        response = await web.put("/api/profile", json=profile(), headers={"referer": f"{SITE}/x"})
        assert response.status_code == 200


async def test_mcp_tokens(app: FastAPI) -> None:
    async with signed_up(app) as web:
        assert (await web.get("/api/mcp-tokens")).json()["active"] is False
        first = (await web.post("/api/mcp-tokens")).json()["token"]
        async with client(app, first) as assistant:
            assert (await assistant.get("/api/profile")).status_code == 200
            # AUTH-08: a replaced token stops working at once.
            second = (await web.post("/api/mcp-tokens")).json()["token"]
            assert (await assistant.get("/api/profile")).status_code == 401
            # An assistant cannot make or manage tokens.
            assert (await assistant.post("/api/mcp-tokens")).status_code == 401
        async with client(app, second) as assistant:
            assert (await assistant.post("/api/mcp-tokens")).status_code == 403
            assert (await web.get("/api/mcp-tokens")).json()["active"] is True
            assert (await web.delete("/api/mcp-tokens")).status_code == 204
            assert (await assistant.get("/api/profile")).status_code == 401


# --- Profile


async def test_profile_defaults_to_the_city_centre(app: FastAPI) -> None:
    async with signed_up(app) as web:
        saved = (await web.put("/api/profile", json=profile(address=" 1 MG Road "))).json()
        assert saved["address"] == "1 MG Road"
        assert saved["allergens"] == ["peanut"]
        assert saved["lat"] == pytest.approx(12.968, abs=0.001)
        pinned = await web.put("/api/profile", json=profile(lat=12.97, lng=77.6))
        assert (pinned.json()["lat"], pinned.json()["lng"]) == (12.97, 77.6)


@pytest.mark.parametrize(
    ("pin", "status"),
    [({"lat": 19.07, "lng": 72.87}, 422), ({"lat": 12.97}, 400), ({"lat": 91, "lng": 0}, 400)],
)
async def test_prof_01_locations_must_be_in_the_city(
    app: FastAPI, pin: dict[str, float], status: int
) -> None:
    async with signed_up(app) as web:
        response = await web.put("/api/profile", json=profile(**pin))
    assert response.status_code == status


async def test_prof_02_ordering_needs_a_profile(app: FastAPI) -> None:
    async with signed_up(app) as web:
        response = await web.get("/api/restaurants")
    assert response.status_code == 409
    assert response.json()["code"] == "PROFILE_REQUIRED"
    assert response.json()["next_step"]


async def test_diet_14_15_an_assistant_cannot_relax_the_profile(app: FastAPI) -> None:
    token = await eval_token(app, diet="veg", allergens=["peanut"])
    async with client(app, token) as assistant:
        response = await assistant.put("/api/profile", json=profile(diet="nonveg", allergens=[]))
        assert response.status_code == 403
        assert (await assistant.get("/api/profile")).json()["profile"]["diet"] == "veg"


async def test_large_bodies_are_refused(app: FastAPI) -> None:
    async with client(app) as anyone:
        response = await anyone.post(
            "/api/eval/token",
            content=b'{"diet": "veg", "city": "Pune", "x": "' + b"a" * 70_000 + b'"}',
            headers={"content-type": "application/json"},
        )
    assert response.status_code == 413
    assert response.json()["code"] == "TOO_LARGE"
