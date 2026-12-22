"""The browser tests' demo model follows the same rules as a careful real one."""

import json

from tests.e2e.demo_model import next_reply


def _tool(name: str, result: dict[str, object]) -> list[dict[str, object]]:
    return [
        {"role": "assistant", "tool_calls": [{"id": "c1", "function": {"name": name}}]},
        {"role": "tool", "tool_call_id": "c1", "content": json.dumps(result)},
    ]


def test_it_never_places_an_order_unless_offered() -> None:
    user = [{"role": "user", "content": "yes"}]
    assert next_reply(user, ["search_restaurants"]).tool_calls[0].name == "search_restaurants"
    assert next_reply(user, ["place_order"]).tool_calls[0].name == "place_order"


def test_it_previews_after_adding_and_repeats_on_request() -> None:
    assert next_reply(_tool("add_to_cart", {"items": []}), []).tool_calls[0].name == (
        "preview_order"
    )
    reply = next_reply([{"role": "user", "content": "repeat: <b>hi</b>"}], [])
    assert reply.text == "<b>hi</b>"
