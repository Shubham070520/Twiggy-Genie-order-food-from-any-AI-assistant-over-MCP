"""A rule-based chat model for browser tests, so the whole journey runs without a real model.

It behaves like a careful assistant with one habit: search for what the user typed, add the
first match, preview, and place the order only when the app offers place_order.
"""

import json
from collections.abc import AsyncIterator
from typing import Any

from twiggy.agent.model import Reply, ToolCall, Usage

ECHO = "repeat:"  # "repeat: <text>" makes the model say <text>, to test how replies render.


def _call(name: str, arguments: dict[str, Any]) -> Reply:
    return Reply(
        text="",
        tool_calls=[ToolCall(f"call_{name}", name, json.dumps(arguments))],
        usage=Usage(1, 1),
    )


def _say(text: str) -> Reply:
    return Reply(text=text, usage=Usage(1, 1))


def next_reply(messages: list[dict[str, Any]], offered: list[str]) -> Reply:
    last = messages[-1]
    if last["role"] == "user":
        text = str(last["content"]).strip()
        if text.lower().startswith(ECHO):
            return _say(text[len(ECHO) :].strip())
        if "place_order" in offered:
            return _call("place_order", {})
        if "my usual" in text.lower():
            return _call("get_usual", {})
        return _call("search_restaurants", {"query": text, "limit": 3})

    if last["role"] != "tool":
        return _say("How can I help?")
    tool = next(
        call["function"]["name"]
        for message in reversed(messages)
        if message["role"] == "assistant"
        for call in message.get("tool_calls") or []
        if call["id"] == last["tool_call_id"]
    )
    result = json.loads(last["content"])
    if "code" in result and "message" in result:
        return _say(f"Sorry: {result['message']}")
    if tool == "search_restaurants":
        dishes = [d for r in result["restaurants"] for d in r["matching_dishes"]]
        if not dishes:
            return _say("I couldn't find that near you. Try another dish?")
        return _call("add_to_cart", {"dish_id": dishes[0]["id"], "quantity": 1})
    if tool == "get_usual":
        usual = [d for d in result["dishes"] if d["problem"] is None]
        if not usual:
            return _say("You have no past orders yet. What would you like?")
        return _call("add_to_cart", {"dish_id": usual[0]["dish_id"], "quantity": 1})
    if tool in {"add_to_cart", "update_cart_item"}:
        return _call("preview_order", {})
    if tool == "preview_order":
        return _say(
            f"Here is your order: **₹{result['total']}**, about {result['eta_minutes']} minutes. "
            "Shall I place it?"
        )
    if tool == "place_order":
        if result.get("status") == "placed":
            return _say("Your order is placed. I'll keep you posted here.")
        return _say("Please confirm once more.")
    return _say("Done.")


class DemoModel:
    name = "demo"

    async def stream(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> AsyncIterator[str | Reply]:
        reply = next_reply(messages, [t["function"]["name"] for t in tools])
        if reply.text:
            yield reply.text
        yield reply
