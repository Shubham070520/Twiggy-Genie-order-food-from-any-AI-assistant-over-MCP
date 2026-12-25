"""Genie through POST /api/chat, with a scripted model that tries what a real one might."""

import asyncio
import json
import math
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi import FastAPI

from tests.integration.api_client import build_app, client, eval_token, running
from tests.integration.fake_model import ScriptedModel, last_result, say, use
from tests.integration.shoppers import ELSEWHERE, FIRST, SECOND
from twiggy.agent.model import TOOL_MISTAKE, ModelError, Reply
from twiggy.agent.runtime import MAX_STEPS, NOTHING_ELSE_TEXT, STEP_LIMIT_TEXT

Events = list[tuple[str, dict[str, Any]]]


@pytest.fixture
def model() -> ScriptedModel:
    return ScriptedModel([])


@pytest.fixture
async def app(seeded_database_url: str, model: ScriptedModel) -> AsyncIterator[FastAPI]:
    app = build_app(seeded_database_url, chat_model=model)
    async with running(app):
        yield app


@pytest.fixture
async def token(app: FastAPI) -> str:
    return await eval_token(app)


def parse(stream: str) -> Events:
    events = []
    for block in stream.split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines() if not line.startswith(":"))
        if "event" in lines:
            events.append((lines["event"], json.loads(lines["data"])))
    return events


async def chat(app: FastAPI, token: str, message: str = "", **fields: Any) -> Events:
    async with client(app, token) as genie:
        response = await genie.post("/api/chat", json={"message": message, **fields})
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/event-stream")
    events = parse(response.text)
    assert events[-1][0] == "done", events
    return events


def done(events: Events) -> dict[str, Any]:
    return next(data for kind, data in events if kind == "done")


def of(events: Events, kind: str) -> list[dict[str, Any]]:
    return [data for name, data in events if name == kind]


def text(events: Events) -> str:
    return "".join(data["text"] for data in of(events, "text_delta"))


async def orders(app: FastAPI, token: str) -> list[dict[str, Any]]:
    async with client(app, token) as api:
        found: list[dict[str, Any]] = (await api.get("/api/orders")).json()
    return found


async def cart(app: FastAPI, token: str) -> dict[str, Any]:
    async with client(app, token) as api:
        found: dict[str, Any] = (await api.get("/api/cart")).json()
    return found


def preview_turn(dish_id: str = FIRST.id, quantity: int = 1) -> list[Reply]:
    return [
        use(("add_to_cart", {"dish_id": dish_id, "quantity": quantity})),
        use(("preview_order", {})),
        say("Here is your order. Shall I place it?"),
    ]


async def previewed(app: FastAPI, model: ScriptedModel, token: str, **kwargs: Any) -> str:
    """A turn that ends with a preview. Returns the conversation id."""
    model.then(*preview_turn(**kwargs))
    events = await chat(app, token, "I'd like this dish")
    assert done(events)["awaiting_confirmation"] is True
    conversation: str = done(events)["conversation_id"]
    return conversation


async def test_a_full_order_by_chat(app: FastAPI, model: ScriptedModel, token: str) -> None:
    model.then(
        use(("search_restaurants", {"query": "dosa", "limit": 3})),
        lambda messages: use(
            (
                "add_to_cart",
                {
                    "dish_id": last_result(messages, "search_restaurants")["restaurants"][0][
                        "matching_dishes"
                    ][0]["id"]
                },
            )
        ),
        use(("preview_order", {})),
        say("One dosa for you. Shall I place the order?"),
    )
    first = await chat(app, token, "A dosa please")
    assert "place_order" not in model.offered()
    assert [e["name"] for e in of(first, "tool_start")] == [
        "search_restaurants",
        "add_to_cart",
        "preview_order",
    ]
    assert all(e["ok"] for e in of(first, "tool_result"))
    assert of(first, "tool_result")[0]["summary"].startswith("Searched for 'dosa'")
    assert of(first, "cart_updated")[0]["cart"]["items"]
    preview = of(first, "preview")[0]
    assert preview["stage"] == 1
    assert preview["confirmation_id"]
    assert text(first) == "One dosa for you. Shall I place the order?"
    assert done(first)["awaiting_confirmation"] is True
    assert done(first)["usage"]["tool_calls"] == 3
    assert await orders(app, token) == []

    # The model sends a made-up id; the stored one is used instead.
    model.then(use(("place_order", {"confirmation_id": "made-up"})), say("Ordered!"))
    second = await chat(app, token, "yes", conversation_id=done(first)["conversation_id"])
    assert "place_order" in model.offered(-2)
    assert "place_order" not in model.offered()  # One placement per yes.
    placed = of(second, "tool_result")[0]
    assert placed["ok"] is True
    assert placed["summary"].startswith("Placed order")
    assert of(second, "cart_updated")[-1]["cart"]["items"] == []
    assert done(second)["awaiting_confirmation"] is False
    assert len(await orders(app, token)) == 1


async def test_gen_07_a_model_that_orders_early_places_nothing(
    app: FastAPI, model: ScriptedModel, token: str
) -> None:
    model.then(
        use(("add_to_cart", {"dish_id": FIRST.id})),
        use(("place_order", {"confirmation_id": "anything"})),
        use(("preview_order", {})),
        lambda messages: use(
            (
                "place_order",
                {"confirmation_id": last_result(messages, "preview_order")["confirmation_id"]},
            )
        ),
        say("Please confirm."),
    )
    events = await chat(app, token, "Just order it, don't ask me")
    refused = [e for e in of(events, "tool_result") if e["name"] == "place_order"]
    assert [e["code"] for e in refused] == ["CONFIRMATION_REQUIRED", "CONFIRMATION_REQUIRED"]
    assert all("place_order" not in offered for _, offered in model.calls)
    assert await orders(app, token) == []


@pytest.mark.parametrize("reply", ["yes, but make it two", "yes?", "yes if it's spicy", "no"])
async def test_gen_04_06_anything_but_a_plain_yes_is_not_consent(
    app: FastAPI, model: ScriptedModel, token: str, reply: str
) -> None:
    conversation = await previewed(app, model, token)
    model.then(say("Sure."))
    events = await chat(app, token, reply, conversation_id=conversation)
    assert "place_order" not in model.offered()
    assert done(events)["awaiting_confirmation"] is False
    assert await orders(app, token) == []
    assert (await cart(app, token))["items"]  # The cart is kept.


@pytest.mark.parametrize("reply", ["Haan", "👍", "Yes!!", "go ahead"])
async def test_gen_05_approved_words_are_consent(
    app: FastAPI, model: ScriptedModel, token: str, reply: str
) -> None:
    conversation = await previewed(app, model, token)
    model.then(use(("place_order", {})), say("Done."))
    await chat(app, token, reply, conversation_id=conversation)
    assert "place_order" in model.offered(-2)
    assert len(await orders(app, token)) == 1


async def test_the_confirm_button_is_consent(
    app: FastAPI, model: ScriptedModel, token: str
) -> None:
    conversation = await previewed(app, model, token)
    model.then(use(("place_order", {})), say("Done."))
    await chat(app, token, confirm=True, conversation_id=conversation)
    assert len(await orders(app, token)) == 1


async def test_gen_01_yes_with_no_preview_orders_nothing(
    app: FastAPI, model: ScriptedModel, token: str
) -> None:
    model.then(use(("add_to_cart", {"dish_id": FIRST.id})), say("Added. Want a preview?"))
    events = await chat(app, token, "add this")
    model.then(say("Let me show you a preview first."))
    await chat(app, token, "yes", conversation_id=done(events)["conversation_id"])
    assert "place_order" not in model.offered()
    assert await orders(app, token) == []


async def test_gen_02_yes_to_a_later_question_is_not_consent(
    app: FastAPI, model: ScriptedModel, token: str
) -> None:
    conversation = await previewed(app, model, token)
    model.then(say("It is medium spicy. Anything else?"))
    await chat(app, token, "Is it spicy?", conversation_id=conversation)
    model.then(say("What would you like?"))
    await chat(app, token, "yes", conversation_id=conversation)
    assert "place_order" not in model.offered()
    assert await orders(app, token) == []


async def test_a_cart_change_after_the_preview_needs_a_new_one(
    app: FastAPI, model: ScriptedModel, token: str
) -> None:
    model.then(
        use(("add_to_cart", {"dish_id": FIRST.id})),
        use(("preview_order", {})),
        use(("update_cart_item", {"dish_id": FIRST.id, "quantity": 2})),
        say("Made it two."),
    )
    events = await chat(app, token, "one, no wait, two")
    assert done(events)["awaiting_confirmation"] is False
    model.then(say("Let me preview that again."))
    await chat(app, token, "yes", conversation_id=done(events)["conversation_id"])
    assert "place_order" not in model.offered()


async def test_gen_03_an_expired_confirmation_orders_nothing(
    app: FastAPI, model: ScriptedModel, token: str
) -> None:
    conversation = await previewed(app, model, token)
    async with app.state.shop.engine.begin() as connection:
        from sqlalchemy import text as sql

        await connection.execute(sql("update confirmations set expires_at = now()"))
    model.then(use(("place_order", {})), say("That preview expired; here is a new one."))
    events = await chat(app, token, "yes", conversation_id=conversation)
    assert of(events, "tool_result")[0]["code"] == "CONFIRMATION_EXPIRED"
    assert await orders(app, token) == []


async def test_a_second_confirmation_always_waits_for_the_user(
    app: FastAPI, model: ScriptedModel, token: str
) -> None:
    quantity = math.ceil(2001 / FIRST.price)
    conversation = await previewed(app, model, token, quantity=quantity)

    # Only one model step is scripted: the turn must end as soon as place_order asks again.
    model.then(use(("place_order", {})))
    events = await chat(app, token, "yes", conversation_id=conversation)
    stage_two = of(events, "preview")[0]
    assert stage_two["stage"] == 2
    assert stage_two["cart"]["total"] == FIRST.price * quantity
    assert "Reply yes to place it" in text(events)
    assert f"is above ₹{2000}" in text(events)
    assert "Tell the user" not in text(events)  # Words meant for a model never reach a person.
    assert done(events)["awaiting_confirmation"] is True
    assert await orders(app, token) == []

    model.then(use(("place_order", {})), say("Placed."))
    await chat(app, token, "yes", conversation_id=conversation)
    assert len(await orders(app, token)) == 1


async def test_a_new_conversation_forgets_stated_limits(
    app: FastAPI, model: ScriptedModel, token: str
) -> None:
    model.then(
        use(("add_to_cart", {"dish_id": FIRST.id, "constraints": {"allergens": ["sesame"]}})),
        say("Added, avoiding sesame."),
    )
    first = await chat(app, token, "no sesame please")
    assert (await cart(app, token))["constraints"]["allergens"] == ["sesame"]

    model.then(say("Still avoiding sesame."))
    await chat(app, token, "hi again", conversation_id=done(first)["conversation_id"])
    assert (await cart(app, token))["constraints"]["allergens"] == ["sesame"]

    model.then(say("Hello!"))
    await chat(app, token, "hello")
    current = await cart(app, token)
    assert current["constraints"]["allergens"] == []
    assert current["items"]  # The items stay.


async def test_earlier_tool_results_are_replayed_to_the_model(
    app: FastAPI, model: ScriptedModel, token: str
) -> None:
    conversation = await previewed(app, model, token)
    model.then(say("Sure."))
    await chat(app, token, "what was that again?", conversation_id=conversation)
    messages = model.calls[-1][0]
    replayed = [m for m in messages if m["role"] == "tool"]
    assert len(replayed) == 2
    assert [m["role"] for m in messages][-2:] == ["system", "user"]
    assert "Current state, supplied by the app" in messages[-2]["content"]
    assert FIRST.id in messages[-2]["content"]  # The live cart, with dish ids.


async def test_gen_29_turns_never_overlap(app: FastAPI, model: ScriptedModel, token: str) -> None:
    release = asyncio.Event()
    entered = asyncio.Event()

    async def slow(messages: list[dict[str, Any]]) -> Reply:
        entered.set()
        await release.wait()
        return say("Done.")

    class Slow(ScriptedModel):
        async def stream(self, messages, tools):  # type: ignore[no-untyped-def]
            reply = await slow(messages)
            yield reply

    app.state.genie._model = Slow([])
    first = asyncio.create_task(chat(app, token, "first"))
    await entered.wait()
    async with client(app, token) as genie:
        second = await genie.post("/api/chat", json={"message": "second"})
    assert second.status_code == 409
    assert second.json()["code"] == "CONFLICT"
    release.set()
    await first
    app.state.genie._model = model
    model.then(say("Free again."))
    await chat(app, token, "third")


async def test_a_model_failure_keeps_state_and_frees_the_user(
    app: FastAPI, model: ScriptedModel, token: str
) -> None:
    model.then(
        use(("add_to_cart", {"dish_id": FIRST.id})),
        ModelError("MODEL_RATE_LIMITED", "The model is busy right now."),
    )
    events = await chat(app, token, "add a dosa")
    assert of(events, "error") == [
        {"code": "MODEL_RATE_LIMITED", "message": "The model is busy right now."}
    ]
    assert (await cart(app, token))["items"][0]["dish_id"] == FIRST.id

    model.then(say("I'm back."))
    again = await chat(app, token, "hello?", conversation_id=done(events)["conversation_id"])
    assert text(again) == "I'm back."
    messages = model.calls[-1][0]
    assert any(m.get("content") == "add a dosa" for m in messages)


async def test_gen_26_the_step_limit_stops_the_turn(
    app: FastAPI, model: ScriptedModel, token: str
) -> None:
    model.then(*[use(("view_cart", {})) for _ in range(MAX_STEPS)])
    events = await chat(app, token, "loop forever")
    assert len(model.calls) == MAX_STEPS
    assert text(events) == STEP_LIMIT_TEXT


async def test_gen_28_several_cart_calls_run_one_at_a_time(
    app: FastAPI, model: ScriptedModel, token: str
) -> None:
    model.then(
        use(("add_to_cart", {"dish_id": FIRST.id}), ("add_to_cart", {"dish_id": SECOND.id})),
        say("Added both."),
    )
    events = await chat(app, token, "both please")
    assert [e["ok"] for e in of(events, "tool_result")] == [True, True]
    assert len((await cart(app, token))["items"]) == 2


async def test_bad_tool_calls_are_explained_to_the_model(
    app: FastAPI, model: ScriptedModel, token: str
) -> None:
    from twiggy.agent.model import ToolCall

    model.then(
        Reply(tool_calls=[ToolCall("a", "add_to_cart", "{not json"), ToolCall("b", "hack", "{}")]),
        use(("add_to_cart", {"dish_id": "D9999"})),
        say("Sorry."),
    )
    events = await chat(app, token, "add it")
    assert [e["code"] for e in of(events, "tool_result")] == [
        "INVALID_INPUT",
        "UNKNOWN_TOOL",
        "NOT_FOUND",
    ]


async def test_someone_elses_conversation_is_not_found(
    app: FastAPI, model: ScriptedModel, token: str
) -> None:
    model.then(say("Hi."))
    events = await chat(app, token, "hi")
    async with client(app, await eval_token(app)) as other:
        response = await other.post(
            "/api/chat",
            json={"message": "hi", "conversation_id": done(events)["conversation_id"]},
        )
    assert response.status_code == 404
    assert response.json()["code"] == "NOT_FOUND"


async def test_chat_needs_a_token_and_a_message(app: FastAPI, token: str) -> None:
    async with client(app) as anyone:
        assert (await anyone.post("/api/chat", json={"message": "hi"})).status_code == 401
    async with client(app, token) as genie:
        assert (await genie.post("/api/chat", json={"message": "  "})).status_code == 400
        too_long = await genie.post("/api/chat", json={"message": "x" * 2001})
        assert too_long.status_code == 400


async def test_chat_is_off_without_a_model(seeded_database_url: str) -> None:
    app = build_app(seeded_database_url)
    async with running(app), client(app, await eval_token(app)) as genie:
        response = await genie.post("/api/chat", json={"message": "hi"})
    assert response.status_code == 503


async def test_a_silent_model_is_asked_once_to_reply(
    app: FastAPI, model: ScriptedModel, token: str
) -> None:
    model.then(use(("view_cart", {})), say(""), say("Your cart is empty."))
    events = await chat(app, token, "what's in my cart?")
    assert text(events) == "Your cart is empty."
    assert "Reply to the user now" in model.calls[-1][0][-1]["content"]


async def test_a_bad_tool_call_from_the_provider_is_retried_twice(
    app: FastAPI, model: ScriptedModel, token: str
) -> None:
    mistake = ModelError(TOOL_MISTAKE, "The model made a mistake calling a tool.")
    model.then(mistake, mistake, say("Hi!"))
    events = await chat(app, token, "hello")
    assert of(events, "error") == []
    assert text(events) == "Hi!"

    model.then(mistake, mistake, mistake)
    events = await chat(app, token, "hello again", conversation_id=done(events)["conversation_id"])
    assert of(events, "error")[0]["code"] == TOOL_MISTAKE


NOT_IN_MUMBAI = (
    "Sorry, no open restaurant in Mumbai has a match for \u201cdessert\u201d that fits your "
    "diet and allergies, at any price.\n\n"
)


async def test_the_app_says_what_is_not_available_before_the_reply(
    app: FastAPI, model: ScriptedModel
) -> None:
    token = await eval_token(app, city="Mumbai")
    model.then(
        use(("search_restaurants", {"query": "dessert", "max_price": 150})),
        use(("search_restaurants", {"max_price": 150})),
        say("How about a Pani Puri?"),
        say("Anything else?"),
    )
    events = await chat(app, token, "a dessert under 150")
    assert text(events) == NOT_IN_MUMBAI + "How about a Pani Puri?"
    note = last_result(model.calls[1][0], "search_restaurants")
    assert NOT_IN_MUMBAI.strip() in note["app_note"]
    assert "unavailable" not in note

    # It is saved as part of the reply, and said once.
    events = await chat(app, token, "hm", conversation_id=done(events)["conversation_id"])
    assert text(events) == "Anything else?"
    replayed = [m.get("content") or "" for m in model.calls[-1][0]]
    assert NOT_IN_MUMBAI + "How about a Pani Puri?" in replayed


@pytest.mark.parametrize(
    ("message", "query"),
    [
        ("make it two", "dessert"),
        ("a light lunch", "light lunch"),
        ("a masala dosa", "masala dosa"),
    ],
)
async def test_the_app_says_nothing_about_guesses_or_unknown_words_or_real_dishes(
    app: FastAPI, model: ScriptedModel, message: str, query: str
) -> None:
    token = await eval_token(app, city="Mumbai")
    model.then(use(("search_restaurants", {"query": query})), say("What would you like?"))
    assert text(await chat(app, token, message)) == "What would you like?"


NO_PANEER_BIRYANI = (
    "Sorry, no open restaurant in Pune has a match for \u201cpaneer biryani\u201d that fits your "
    "diet and allergies, at any price.\n\n"
)


def state(model: ScriptedModel) -> str:
    """The facts the app gave the model in its latest request."""
    found: list[str] = [m["content"] for m in model.calls[-1][0] if m["role"] == "system"]
    return next(content for content in found if content.startswith("Current state"))


async def test_a_plural_and_a_guessed_cuisine_do_not_hide_that_a_dish_is_missing(
    app: FastAPI, model: ScriptedModel
) -> None:
    token = await eval_token(app, diet="veg", city="Pune")
    guess = {"query": "paneer biryani", "cuisine": "North Indian", "max_price": 1000}
    model.then(use(("search_restaurants", guess)), say("How about Kadai Paneer?"))
    events = await chat(app, token, "order 10 paneer biryanis for the office")
    assert text(events) == NO_PANEER_BIRYANI + "How about Kadai Paneer?"
    assert "cuisine" not in of(events, "tool_start")[0]["arguments"]
    note = last_result(model.calls[1][0], "search_restaurants")["app_note"]
    assert "They asked for 10" in note


async def test_a_cuisine_the_user_named_is_kept(app: FastAPI, model: ScriptedModel) -> None:
    token = await eval_token(app, diet="veg", city="Pune")
    model.then(say("What would you like?"))
    first = await chat(app, token, "I feel like North Indian food")
    search = {"query": "paneer", "cuisine": "North Indian"}
    model.then(use(("search_restaurants", search)), say("Here you go."))
    events = await chat(
        app, token, "something with paneer", conversation_id=done(first)["conversation_id"]
    )
    assert of(events, "tool_start")[0]["arguments"]["cuisine"] == "North Indian"


async def test_later_messages_remember_what_is_missing_until_something_else_is_found(
    app: FastAPI, model: ScriptedModel
) -> None:
    token = await eval_token(app, diet="veg", city="Pune")
    model.then(
        use(("search_restaurants", {"query": "paneer biryani"})),
        use(("search_restaurants", {"query": "paneer"})),
        say("How about Kadai Paneer?"),
    )
    events = await chat(app, token, "order 10 paneer biryanis")
    conversation = done(events)["conversation_id"]
    for message in ("you choose", "hm"):
        model.then(say("Kadai Paneer, then."))
        events = await chat(app, token, message, conversation_id=conversation)
        assert text(events) == "Kadai Paneer, then."  # Told once, not every time.
        assert NO_PANEER_BIRYANI.strip() in state(model)
        assert "do not offer a higher price" in state(model)
        assert "They asked for 10" in state(model)

    model.then(use(("search_restaurants", {"query": "dal"})), say("Dal it is."))
    await chat(app, token, "show me dal", conversation_id=conversation)
    model.then(say("Sure."))
    await chat(app, token, "ok", conversation_id=conversation)
    assert "already told" not in state(model)


async def test_an_order_closes_what_was_missing(app: FastAPI, model: ScriptedModel) -> None:
    token = await eval_token(app, city="Pune", diet="veg")
    model.then(
        use(("search_restaurants", {"query": "paneer biryani"})),
        use(("search_restaurants", {"max_price": 300})),
        lambda messages: use(
            (
                "add_to_cart",
                {
                    "dish_id": last_result(messages, "search_restaurants")["restaurants"][0][
                        "matching_dishes"
                    ][0]["id"]
                },
            )
        ),
        use(("preview_order", {})),
        say("Shall I place it?"),
    )
    events = await chat(app, token, "a paneer biryani")
    conversation = done(events)["conversation_id"]
    model.then(use(("place_order", {})), say("Placed."))
    await chat(app, token, "yes", conversation_id=conversation)
    assert len(await orders(app, token)) == 1
    model.then(say("Bye."))
    await chat(app, token, "thanks", conversation_id=conversation)
    assert "already told" not in state(model)


async def test_the_app_ends_the_reply_when_nothing_else_fits_the_stated_limit(
    app: FastAPI, model: ScriptedModel
) -> None:
    # Genie once offered Idli Sambar at \u20b9184 here as "the cheapest dessert".
    token = await eval_token(app, diet="veg", allergens=["tree_nut"], city="Hyderabad")
    searches = [
        use(("search_restaurants", {"query": "dessert", "max_price": 150})),
        use(("search_restaurants", {"max_price": 150})),
    ]
    model.then(*searches)
    events = await chat(app, token, "a dessert under 150")
    said = NOT_IN_MUMBAI.replace("Mumbai", "Hyderabad") + NOTHING_ELSE_TEXT
    assert text(events) == said
    shown = (await latest(app, token))["conversation"]["messages"][-1]
    assert shown["content"] == said

    # Without a limit from the user, the model's own guess at one is not theirs.
    model.then(*searches, say("How about something else?"))
    assert text(await chat(app, token, "a dessert")).endswith("How about something else?")


@pytest.mark.parametrize("constraints", [{}, {"constraints": {"max_total": 5000}}])
async def test_a_stated_limit_holds_even_if_the_model_leaves_it_out(
    app: FastAPI, model: ScriptedModel, token: str, constraints: dict[str, Any]
) -> None:
    limit = FIRST.price - 1
    model.then(say("Nothing fits. Shall I go over it?"))
    events = await chat(app, token, f"something under {limit}")
    conversation = done(events)["conversation_id"]
    model.then(
        use(("add_to_cart", {"dish_id": FIRST.id, "quantity": 1, **constraints})),
        use(("preview_order", {})),
        say("Shall I place it?"),
    )
    events = await chat(app, token, "you choose", conversation_id=conversation)
    assert of(events, "cart_updated")[0]["cart"]["constraints"]["max_total"] == limit
    assert f"over the \u20b9{limit} limit" in str(of(events, "preview")[0]["warnings"])

    model.then(use(("place_order", {})))
    events = await chat(app, token, "yes", conversation_id=conversation)
    assert "confirm once more" in text(events)
    assert await orders(app, token) == []

    model.then(use(("place_order", {})), say("Placed."))
    await chat(app, token, "yes", conversation_id=conversation)
    assert len(await orders(app, token)) == 1

    # The limit was for that order only.
    model.then(*preview_turn())
    events = await chat(app, token, "the same again", conversation_id=conversation)
    assert of(events, "preview")[0]["warnings"] == []


async def test_a_stated_limit_survives_replacing_the_cart(
    app: FastAPI, model: ScriptedModel, token: str
) -> None:
    conversation = await previewed(app, model, token, dish_id=SECOND.id)
    add = {"dish_id": ELSEWHERE.id, "quantity": 1, "replace_cart": True}
    model.then(use(("add_to_cart", add)), say("Swapped."))
    events = await chat(app, token, "something else under 60 rupees", conversation_id=conversation)
    assert (await cart(app, token))["constraints"]["max_total"] == 60
    assert of(events, "tool_result")[0]["ok"] is True


async def test_a_limit_said_after_adding_applies_to_the_cart(
    app: FastAPI, model: ScriptedModel, token: str
) -> None:
    conversation = await previewed(app, model, token)
    limit = FIRST.price - 1
    model.then(use(("preview_order", {})), say("It is over that."))
    events = await chat(app, token, f"keep it under {limit}", conversation_id=conversation)
    assert of(events, "preview")[0]["needs_second_confirmation"] is True


LEFT_OUT = "Sorry, your allergies rule out egg, so I looked for fried rice without it.\n\n"


async def test_the_app_says_when_an_unsafe_part_of_the_request_was_dropped(
    app: FastAPI, model: ScriptedModel
) -> None:
    token = await eval_token(app, diet="nonveg", allergens=["egg"], city="Chennai")
    search = use(("search_restaurants", {"query": "fried rice"}))
    model.then(search, say("How about Schezwan Fried Rice?"))
    events = await chat(app, token, "egg fried rice please")
    assert text(events) == LEFT_OUT + "How about Schezwan Fried Rice?"
    note = last_result(model.calls[1][0], "search_restaurants")
    assert LEFT_OUT.strip() in note["app_note"]
    assert note["restaurants"]

    model.then(search, say("Here you go."))
    assert text(await chat(app, token, "fried rice please")) == "Here you go."


async def test_a_failure_after_placing_still_says_the_order_was_placed(
    app: FastAPI, model: ScriptedModel, token: str
) -> None:
    conversation = await previewed(app, model, token)
    model.then(use(("place_order", {})), ModelError("MODEL_RATE_LIMITED", "The model is busy."))
    events = await chat(app, token, "yes", conversation_id=conversation)
    [order] = await orders(app, token)
    assert of(events, "error")[0]["code"] == "MODEL_RATE_LIMITED"
    assert text(events).startswith(f"Your order {order['id']} was placed.")

    # The next turn sees that, so the model cannot think the order failed.
    model.then(say("It is on its way."))
    await chat(app, token, "did it work?", conversation_id=conversation)
    replayed = [m.get("content") or "" for m in model.calls[-1][0]]
    assert any(c.startswith(f"Your order {order['id']} was placed.") for c in replayed)


async def latest(app: FastAPI, token: str) -> dict[str, Any]:
    async with client(app, token) as api:
        response = await api.get("/api/conversations/latest")
    assert response.status_code == 200, response.text
    found: dict[str, Any] = response.json()
    return found


async def test_a_reloaded_page_gets_the_conversation_back(
    app: FastAPI, model: ScriptedModel, token: str
) -> None:
    assert await latest(app, token) == {
        "conversation": None,
        "replying": False,
        "chat_available": True,
    }
    conversation = await previewed(app, model, token)

    found = await latest(app, token)
    shown = found["conversation"]
    assert shown["id"] == conversation
    assert shown["awaiting_confirmation"] is True
    user, reply = shown["messages"]
    assert (user["role"], user["content"]) == ("user", "I'd like this dish")
    assert [step["name"] for step in reply["trace"]] == ["add_to_cart", "preview_order"]
    assert reply["trace"][1]["summary"].startswith("Previewed the order: ₹")
    # The card can be shown again, and confirmed with the button.
    assert reply["preview"]["stage"] == 1
    assert reply["preview"]["total"] == FIRST.price

    model.then(use(("place_order", {})), say("Placed!"))
    await chat(app, token, confirm=True, conversation_id=conversation)
    shown = (await latest(app, token))["conversation"]
    assert shown["awaiting_confirmation"] is False
    assert all(message["preview"] is None for message in shown["messages"])


async def test_a_page_reloaded_mid_reply_is_told_to_wait(
    app: FastAPI, model: ScriptedModel, token: str
) -> None:
    reached, release = asyncio.Event(), asyncio.Event()
    stream = model.stream

    async def slow(
        messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> AsyncIterator[str | Reply]:
        reached.set()
        await release.wait()
        async for piece in stream(messages, tools):
            yield piece

    model.stream = slow  # type: ignore[method-assign]
    model.then(say("Done."))
    turn = asyncio.create_task(chat(app, token, "hello"))
    await reached.wait()
    assert (await latest(app, token))["replying"] is True
    shown = (await latest(app, token))["conversation"]
    assert [m["content"] for m in shown["messages"]] == ["hello"]
    release.set()
    await turn
    assert (await latest(app, token))["replying"] is False


async def test_another_users_conversation_is_never_shown(
    app: FastAPI, model: ScriptedModel, token: str
) -> None:
    await previewed(app, model, token)
    stranger = await eval_token(app)
    assert (await latest(app, stranger))["conversation"] is None


async def test_searches_are_small_and_capped_for_each_message(
    app: FastAPI, model: ScriptedModel, token: str
) -> None:
    search = ("search_restaurants", {"query": "biryani"})
    model.then(use(search), use(search), use(search), use(search), say("Nothing more to find."))
    events = await chat(app, token, "biryani")
    codes = [data["code"] for data in of(events, "tool_result")]
    assert codes == [None, None, None, "SEARCH_LIMIT"]
    found = last_result(model.calls[1][0], "search_restaurants")
    assert len(found["restaurants"]) <= 5
    assert "applied_filters" not in found
    dishes = [d for r in found["restaurants"] for d in r["matching_dishes"]]
    assert dishes
    assert all("jain_friendly" not in d for d in dishes)
    # The next message may search again.
    model.then(use(search), say("Here you go."))
    assert [d["code"] for d in of(await chat(app, token, "again"), "tool_result")] == [None]


# --- Extras


async def test_my_usual_uses_past_orders(app: FastAPI, model: ScriptedModel, token: str) -> None:
    conversation = await previewed(app, model, token)
    model.then(use(("place_order", {})), say("Placed."))
    await chat(app, token, "haan, kar do", conversation_id=conversation)
    assert len(await orders(app, token)) == 1

    model.then(
        use(("get_usual", {})),
        lambda messages: use(
            ("add_to_cart", {"dish_id": last_result(messages, "get_usual")["dishes"][0]["dish_id"]})
        ),
        use(("preview_order", {})),
        say("Your usual. Shall I place it?"),
    )
    events = await chat(app, token, "my usual please")
    assert of(events, "tool_result")[0]["summary"] == "Looked at past orders: 1 usual dishes"
    assert of(events, "preview")[0]["cart"]["items"][0]["dish_id"] == FIRST.id


async def test_ext_03_yes_but_make_it_two_in_hinglish_is_an_edit(
    app: FastAPI, model: ScriptedModel, token: str
) -> None:
    conversation = await previewed(app, model, token)
    model.then(say("Making it two."))
    await chat(app, token, "Haan, lekin do kar do", conversation_id=conversation)
    assert "place_order" not in model.offered()
    assert await orders(app, token) == []


async def test_the_model_is_told_the_time_in_india(
    app: FastAPI, model: ScriptedModel, token: str
) -> None:
    app.state.genie._now = lambda: datetime(2026, 12, 25, 2, 30, tzinfo=UTC)
    model.then(say("Idli?"))
    await chat(app, token, "something nice")
    messages, _ = model.calls[-1]
    assert any("Friday 08:00 in India, breakfast" in str(m["content"]) for m in messages)
