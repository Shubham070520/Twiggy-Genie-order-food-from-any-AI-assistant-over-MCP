"""One Genie turn: the tool loop, the confirmation gate, and the events the web app shows.

Genie reaches the shop only through the MCP tools, with the user's own token. The model never
decides whether the user agreed to an order: place_order is offered only when the last reply
showed a preview and the user's message is a plain yes, and the stored confirmation id is used
whatever id the model sends.
"""

import asyncio
import json
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID

import structlog
from mcp import Client
from mcp.types import Tool

from twiggy.agent import clock, prompt
from twiggy.agent.consent import is_affirmative
from twiggy.agent.model import (
    TOOL_MISTAKE,
    ChatModel,
    ModelError,
    Reply,
    ToolCall,
    Usage,
    parse_arguments,
)
from twiggy.domain import accounts, cart, conversations
from twiggy.domain.conversations import StoredMessage, TurnStart
from twiggy.domain.limits import stated_limit
from twiggy.domain.matching import asked_quantity, dropped_request, search_words
from twiggy.domain.shop import Shop
from twiggy.domain.types import Diet, MessageRole

log = structlog.get_logger()

Connector = Callable[[str], AbstractAsyncContextManager[Client]]

MAX_STEPS = 8
RESULT_LIMIT = 16_000  # Characters of one tool result kept for the model.
DETAILED_TURNS = 3  # Earlier replies are replayed as text only.
HEARTBEAT_SECONDS = 15
CART_TOOLS = frozenset({"add_to_cart", "update_cart_item"})
# Each model request costs tokens and counts against the provider's limits, so Genie keeps them
# small: searches return fewer restaurants unless the model asks for more, and repeated searches
# for one message are cut off.
SEARCH_LIMIT = 5
MAX_SEARCHES = 3
# Schema keys that only repeat what the server checks anyway.
_SCHEMA_NOISE = frozenset({"title", "maxLength", "minLength", "maxItems", "minItems"})
# Result fields the model does not need: the diet and city are already applied, and the
# filters it sent are echoed back. The web app still gets the full result.
# `unavailable` reaches it as part of UNAVAILABLE_NOTE instead.
_RESULT_NOISE = frozenset(
    {"jain_friendly", "open_hours", "price_band", "city", "applied_filters", "unavailable"}
)
# Groq rejects a tool call the model wrote badly. Asking again usually works.
MODEL_TRIES = 3

STEP_LIMIT_TEXT = (
    "I've taken several steps without finishing, so I've stopped to check with you. "
    "The cart shows where things stand. How would you like to continue?"
)
EMPTY_REPLY_TEXT = "Sorry, I didn't catch that. Could you say it another way?"
# Said by the app, because Genie presented the cheapest dish of any kind as the one asked for.
NOTHING_ELSE_TEXT = (
    "Nothing else that is safe for you fits the limits you gave either. Would you like to change "
    "one of them, or shall I show you the closest dishes?"
)
UNAVAILABLE_NOTE = (
    "The app starts your reply to the user with this: {} Do not repeat it, and do not offer a "
    "higher price or a longer time for it. Only offer dishes that another search returns."
)
QUANTITY_NOTE = " They asked for {0}, so offer and add {0} of the dish you suggest instead."
LEFT_OUT_NOTE = "The app starts your reply to the user with this: {} Do not repeat it."
REPLY_NUDGE = "Reply to the user now, in a sentence or two, based on the tool results above."


@dataclass(frozen=True)
class Event:
    type: str
    data: dict[str, Any]


class TurnInProgress(Exception):
    """The user already has a reply being written. Turns never overlap."""


@dataclass(frozen=True)
class Turn:
    user_id: UUID
    started: TurnStart
    message: str
    consented: bool


@dataclass
class _Gate:
    """What may be ordered in this turn."""

    pending: str | None
    can_place: bool
    latest_preview: str | None = None
    placed_order: str | None = None
    # The preview card shown by the latest tool call, saved so a reloaded page can show it again.
    card: dict[str, Any] | None = None
    searches: int = 0
    # Said by the app before the reply, so that it does not depend on the model.
    notice: str | None = None
    told: str = ""
    missing: bool = False  # Nothing matches this message's request at any price.
    # The price limit the user last stated for this order, read from their own words.
    max_total: int | None = None


@dataclass
class _Result:
    text: str
    is_error: bool
    structured: dict[str, Any] | None = None
    code: str | None = None


def _problem(code: str, message: str, next_step: str) -> _Result:
    body = {"code": code, "message": message, "next_step": next_step}
    return _Result(json.dumps(body), True, None, code)


@dataclass
class _Record:
    """The trace of one turn, saved with the reply."""

    steps: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])
    usage: Usage = field(default_factory=Usage)
    tool_calls: int = 0


class Genie:
    def __init__(
        self,
        shop: Shop,
        model: ChatModel,
        connect: Connector,
        max_steps: int = MAX_STEPS,
        now: Callable[[], datetime] = clock.now,
    ) -> None:
        self._shop = shop
        self._model = model
        self._connect = connect
        self._max_steps = max_steps
        self._now = now
        self._busy: set[UUID] = set()
        self._tasks: set[asyncio.Task[None]] = set()

    async def start(
        self, user_id: UUID, conversation_id: UUID | None, message: str, confirm: bool
    ) -> Turn:
        """Saves the user's message and decides whether it confirms the pending preview."""
        if user_id in self._busy:
            raise TurnInProgress
        self._busy.add(user_id)
        try:
            started = await conversations.start_turn(
                self._shop.engine, user_id, conversation_id, message
            )
            if started.is_new:
                await cart.forget_stated_constraints(self._shop.engine, user_id)
            if limit := stated_limit(message):
                await cart.state_limit(self._shop.engine, user_id, limit)
        except BaseException:
            self._busy.discard(user_id)
            raise
        consented = started.pending_confirmation_id is not None and (
            confirm or is_affirmative(message)
        )
        return Turn(user_id, started, message, consented)

    def run(self, turn: Turn, token: str) -> AsyncIterator[Event | None]:
        """Events for the turn; None means nothing new for a while, so send a heartbeat.

        The turn runs in its own task, so it finishes and is saved even if the reader leaves.
        """
        queue: asyncio.Queue[Event | None] = asyncio.Queue()
        task = asyncio.create_task(self._run(turn, token, queue.put_nowait))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return self._drain(queue, task)

    def is_replying(self, user_id: UUID) -> bool:
        """True while a reply for this user is being written."""
        return user_id in self._busy

    async def wait_for_turns(self) -> None:
        """For tests and shutdown: lets running turns finish."""
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)

    @staticmethod
    async def _drain(
        queue: asyncio.Queue[Event | None], task: asyncio.Task[None]
    ) -> AsyncIterator[Event | None]:
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), HEARTBEAT_SECONDS)
            except TimeoutError:
                if task.done() and queue.empty():
                    return
                yield None
                continue
            if event is None:
                return
            yield event

    async def _run(self, turn: Turn, token: str, emit: Callable[[Event | None], None]) -> None:
        started = turn.started
        gate = _Gate(
            started.pending_confirmation_id,
            turn.consented,
            max_total=stated_limit(turn.message) or _earlier_limit(started.history),
        )
        record = _Record()
        text = ""
        failure: Exception | None = None
        try:
            async with self._connect(token) as client:
                # Caught in here, because the MCP client wraps anything that leaves its block.
                try:
                    text = await self._loop(turn, client, gate, record, emit)
                except Exception as error:
                    failure = error
        except Exception as error:
            failure = failure or error
        if failure is not None:
            if isinstance(failure, ModelError):
                code, message = failure.code, failure.message
            else:
                log.error("chat turn failed", error=type(failure).__name__, exc_info=failure)
                code = "INTERNAL_ERROR"
                message = "Something went wrong. Your cart is as shown; please try again."
            emit(Event("error", {"code": code, "message": message}))
            # What the tools did still stands, and the most important part is said first.
            done_so_far = (
                f"Your order {gate.placed_order} was placed. " if gate.placed_order else ""
            )
            text = f"{done_so_far}Sorry, I couldn't finish my reply. {message}"
            emit(Event("text_delta", {"text": text}))
        try:
            usage = {
                "model": self._model.name,
                "prompt_tokens": record.usage.prompt_tokens,
                "completion_tokens": record.usage.completion_tokens,
                "steps": len(record.steps),
                "tool_calls": record.tool_calls,
            }
            message_id = await conversations.finish_turn(
                self._shop.engine,
                started.conversation_id,
                text,
                record.steps,
                usage,
                gate.latest_preview,
            )
            emit(
                Event(
                    "done",
                    {
                        "conversation_id": str(started.conversation_id),
                        "message_id": message_id,
                        "awaiting_confirmation": gate.latest_preview is not None,
                        "usage": usage,
                    },
                )
            )
        except Exception as error:
            log.exception("could not save the chat turn", error=type(error).__name__)
            emit(Event("error", {"code": "INTERNAL_ERROR", "message": "The reply was not saved."}))
        finally:
            self._busy.discard(turn.user_id)
            emit(None)

    async def _loop(
        self,
        turn: Turn,
        client: Client,
        gate: _Gate,
        record: _Record,
        emit: Callable[[Event | None], None],
    ) -> str:
        tools = {tool.name: tool for tool in (await client.list_tools()).tools}
        current_cart = await _structured(client, "view_cart", {})
        profile = (await accounts.get_account(self._shop.engine, turn.user_id)).profile
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": prompt.SYSTEM},
            *_replay(turn.started.history),
            {
                "role": "system",
                "content": prompt.context(
                    profile,
                    current_cart,
                    gate.can_place,
                    is_affirmative(turn.message),
                    now=self._now(),
                    gap=None if gate.can_place else _open_gap(turn.started.history),
                ),
            },
            {"role": "user", "content": turn.message},
        ]

        # The user's own words in this conversation, to tell their filters from the model's guesses.
        said = {
            word
            for text in [
                turn.message,
                *(m.content for m in turn.started.history if m.role == MessageRole.USER),
            ]
            for word in search_words(text)
        }
        nudged = False
        for _ in range(self._max_steps):
            reply = await self._ask(messages, _specs(tools, gate.can_place), gate, emit)
            record.usage.add(reply.usage)
            step: dict[str, Any] = {"text": reply.text, "calls": []}
            record.steps.append(step)
            if not reply.tool_calls:
                if reply.text.strip():
                    return gate.told + reply.text
                if not nudged and record.tool_calls:
                    # Some models stop after a tool call without saying anything. Ask once.
                    nudged = True
                    messages.append({"role": "system", "content": REPLY_NUDGE})
                    continue
                emit(Event("text_delta", {"text": EMPTY_REPLY_TEXT}))
                return EMPTY_REPLY_TEXT

            messages.append(_assistant_message(reply.text, reply.tool_calls))
            # One at a time, in order, even if the model asked for several at once.
            for call in reply.tool_calls:
                record.tool_calls += 1
                gate.card = None
                result, ends_turn = await self._execute(client, tools, call, gate, emit, said)
                gap = None
                if call.name == "search_restaurants":
                    gap = _note_gap(turn.message, gate, result)
                    gate.missing = gate.missing or bool(gap)
                    if gate.missing and gate.max_total and _found_nothing_at_all(result):
                        ends_turn = NOTHING_ELSE_TEXT
                step["calls"].append(
                    {
                        "id": call.id,
                        "name": call.name,
                        "arguments": call.arguments,
                        "result": result.text[:RESULT_LIMIT],
                        "is_error": result.is_error,
                        "summary": summarize(
                            call.name, parse_arguments(call.arguments) or {}, result
                        ),
                        "card": gate.card,
                        "gap": gap,
                    }
                )
                messages.append(
                    {"role": "tool", "tool_call_id": call.id, "content": result.text[:RESULT_LIMIT]}
                )
                if ends_turn is not None:
                    # A second confirmation must reach the user before anything else happens.
                    if gate.notice and not gate.told:
                        ends_turn = f"{gate.notice}\n\n{ends_turn}"
                        emit(Event("text_delta", {"text": ends_turn}))
                        return ends_turn
                    emit(Event("text_delta", {"text": ends_turn}))
                    return gate.told + ends_turn

        emit(Event("text_delta", {"text": STEP_LIMIT_TEXT}))
        return STEP_LIMIT_TEXT

    async def _ask(
        self,
        messages: list[dict[str, Any]],
        specs: list[dict[str, Any]],
        gate: _Gate,
        emit: Callable[[Event | None], None],
    ) -> Reply:
        for attempt in range(1, MODEL_TRIES + 1):
            reply: Reply | None = None
            wrote = False
            try:
                async for piece in self._model.stream(messages, specs):
                    if isinstance(piece, Reply):
                        reply = piece
                    else:
                        if gate.notice and not gate.told:
                            gate.told = f"{gate.notice}\n\n"
                            emit(Event("text_delta", {"text": gate.told}))
                        wrote = True
                        emit(Event("text_delta", {"text": piece}))
            except ModelError as error:
                if error.code == TOOL_MISTAKE and attempt < MODEL_TRIES and not wrote:
                    continue  # Nothing reached the user yet, so ask again.
                raise
            if reply is None:
                raise ModelError("MODEL_UNAVAILABLE", "The model gave no answer.")
            return reply
        raise AssertionError("unreachable")

    async def _execute(
        self,
        client: Client,
        tools: dict[str, Tool],
        call: ToolCall,
        gate: _Gate,
        emit: Callable[[Event | None], None],
        said: set[str],
    ) -> tuple[_Result, str | None]:
        """Runs one tool call. Returns its result, and text that ends the turn, if any."""
        arguments = parse_arguments(call.arguments)
        if call.name == "search_restaurants" and arguments:
            _drop_guessed_cuisine(arguments, said)
        if call.name == "add_to_cart" and arguments and gate.max_total:
            _keep_limit(arguments, gate.max_total)
        emit(Event("tool_start", {"id": call.id, "name": call.name, "arguments": arguments or {}}))
        if arguments is None:
            result = _problem(
                "INVALID_INPUT",
                "The arguments were not a JSON object.",
                "Call the tool again with valid JSON arguments.",
            )
        elif call.name == "place_order":
            if not gate.can_place or gate.pending is None:
                result = _problem(
                    "CONFIRMATION_REQUIRED",
                    "The user has not confirmed a preview in this message, so nothing was ordered.",
                    "Call preview_order, show the preview, and wait for the user to confirm.",
                )
            else:
                gate.can_place = False  # One placement per yes.
                # The stored id is used whatever the model sent.
                result = await _call(client, "place_order", {"confirmation_id": gate.pending})
        elif call.name not in tools:
            result = _problem(
                "UNKNOWN_TOOL", "There is no tool with that name.", "Use one of the listed tools."
            )
        elif call.name == "search_restaurants" and gate.searches >= MAX_SEARCHES:
            result = _problem(
                "SEARCH_LIMIT",
                f"You have already searched {MAX_SEARCHES} times for this message.",
                "Stop searching. Tell the user what you found, or that nothing matches, and "
                "offer the real options you already have.",
            )
        else:
            if call.name == "search_restaurants":
                gate.searches += 1
                arguments.setdefault("limit", SEARCH_LIMIT)
            result = await _call(client, call.name, arguments)

        ends_turn = None
        if not result.is_error and result.structured is not None:
            ends_turn = await self._after(client, call.name, result.structured, gate, emit)
        emit(
            Event(
                "tool_result",
                {
                    "id": call.id,
                    "name": call.name,
                    "ok": not result.is_error,
                    "code": result.code,
                    "summary": summarize(call.name, arguments or {}, result),
                },
            )
        )
        return result, ends_turn

    async def _after(
        self,
        client: Client,
        name: str,
        output: dict[str, Any],
        gate: _Gate,
        emit: Callable[[Event | None], None],
    ) -> str | None:
        if name in CART_TOOLS:
            gate.latest_preview = None  # Any cart change needs a new preview.
            emit(Event("cart_updated", {"cart": output}))
        elif name == "preview_order":
            gate.latest_preview = output["confirmation_id"]
            gate.card = {"stage": 1, **output}
            emit(Event("preview", gate.card))
        elif name == "place_order":
            gate.latest_preview = None
            if output["status"] == "confirmation_required":
                gate.latest_preview = output["confirmation_id"]
                latest = await _structured(client, "view_cart", {})
                gate.card = {"stage": 2, **output, "cart": latest}
                emit(Event("preview", gate.card))
                reasons = " ".join(output.get("reasons") or [])
                return (
                    f"Before I place it, please confirm once more. {reasons} "
                    "Reply yes to place it, or tell me what to change."
                )
            gate.placed_order = (output.get("order") or {}).get("id")
            emit(Event("cart_updated", {"cart": await _structured(client, "view_cart", {})}))
        return None


def _drop_guessed_cuisine(arguments: dict[str, Any], said: set[str]) -> None:
    """Removes a cuisine the user never named from a search for a dish they did name.

    It can only hide matches, and a dish missing from one cuisine may exist in another.
    """
    cuisine, query = arguments.get("cuisine"), arguments.get("query")
    if not isinstance(cuisine, str) or not isinstance(query, str):
        return
    dish = set(search_words(query))
    if dish and dish <= said and not set(search_words(cuisine)) <= said:
        del arguments["cuisine"]


def _found_nothing_at_all(result: _Result) -> bool:
    """A search for any dish, within some limits, that was empty."""
    found = result.structured
    if found is None or found.get("restaurants"):
        return False
    filters = found.get("applied_filters") or {}
    return not search_words(f"{filters.get('cuisine') or ''} {filters.get('query') or ''}")


def _keep_limit(arguments: dict[str, Any], max_total: int) -> None:
    """Adds the user's price limit to a dish being added, in case the model left it out.

    The cart has it already, but forgets it if this dish replaces another restaurant's.
    """
    constraints = arguments.get("constraints") or {}
    if not isinstance(constraints, dict):
        return  # The tool explains what is wrong with it.
    given = constraints.get("max_total")
    if given is None or (type(given) is int and given > max_total):
        arguments["constraints"] = {**constraints, "max_total": max_total}


def _placed(message: StoredMessage) -> bool:
    calls = [call for step in message.tool_trace or [] for call in step.get("calls") or []]
    return any(
        call["name"] == "place_order" and '"status":"placed"' in call["result"] for call in calls
    )


def _earlier_limit(history: list[StoredMessage]) -> int | None:
    """The price limit last stated in this conversation, unless an order was placed since."""
    for message in reversed(history):
        if message.role == MessageRole.USER:
            if limit := stated_limit(message.content):
                return limit
        elif _placed(message):
            return None
    return None


def _open_gap(history: list[StoredMessage]) -> dict[str, Any] | None:
    """The user's latest request, if the app said that nothing matches it at any price.

    It is closed by an order, or by a later message whose own request was found.
    """
    for message in reversed(history):
        calls = [call for step in message.tool_trace or [] for call in step.get("calls") or []]
        gaps: list[dict[str, Any]] = [call["gap"] for call in calls if call.get("gap") is not None]
        if any(gaps):
            return next(gap for gap in gaps if gap)
        if gaps or _placed(message):
            return None
    return None


def _note_gap(message: str, gate: _Gate, result: _Result) -> dict[str, Any] | None:
    """Has the app say that what the user asked for is not available, or was left out as unsafe.

    Only when the search used the user's own words: the model also tries guesses of its own.
    Returns what to remember for later messages: the gap, or {} if the request was found.
    """
    found = result.structured or {}
    filters = found.get("applied_filters") or {}
    asked = search_words(f"{filters.get('cuisine') or ''} {filters.get('query') or ''}")
    if not asked or not set(asked) <= set(search_words(message)):
        return None
    sentence, note = found.get("unavailable"), UNAVAILABLE_NOTE
    gap: dict[str, Any] | None = {} if found.get("restaurants") else None
    if sentence:
        quantity = asked_quantity(message, asked)
        gap = {"said": sentence, "quantity": quantity}
        note += QUANTITY_NOTE.format(quantity) if quantity else ""
    rules = found.get("applied_constraints")
    if not sentence and rules:
        dropped = dropped_request(message, asked, Diet(rules["diet"]), rules["allergens"])
        if dropped:
            sentence = f"Sorry, {dropped}, so I looked for {' '.join(asked)} without it."
            note = LEFT_OUT_NOTE
    if not sentence:
        return gap
    gate.notice = gate.notice or sentence
    result.text = json.dumps(
        {**for_model(found), "app_note": note.format(sentence)},
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return gap


async def _call(client: Client, name: str, arguments: dict[str, Any]) -> _Result:
    result = await client.call_tool(name, arguments)
    text = "".join(getattr(block, "text", "") for block in result.content)
    if result.is_error:
        try:
            code = json.loads(text).get("code")
        except (json.JSONDecodeError, AttributeError):
            code = None
        return _Result(text, True, None, code if isinstance(code, str) else None)
    structured = result.structured_content
    if isinstance(structured, dict):
        text = json.dumps(for_model(structured), ensure_ascii=False, separators=(",", ":"))
        return _Result(text, False, structured)
    return _Result(text, False, None)


async def _structured(
    client: Client, name: str, arguments: dict[str, Any]
) -> dict[str, Any] | None:
    result = await _call(client, name, arguments)
    return result.structured


def _specs(tools: dict[str, Tool], can_place: bool) -> list[dict[str, Any]]:
    specs = []
    for tool in tools.values():
        if tool.name == "place_order":
            if not can_place:
                continue  # Withheld until the user confirms a preview.
            specs.append(
                {
                    "type": "function",
                    "function": {
                        "name": "place_order",
                        "description": "Place the order the user just confirmed. It takes no "
                        "arguments: the app supplies the confirmation.",
                        "parameters": {"type": "object", "properties": {}},
                    },
                }
            )
            continue
        specs.append(
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description or "",
                    "parameters": compact_schema(tool.input_schema),
                },
            }
        )
    return specs


def for_model(value: Any) -> Any:
    """A tool result without the fields in _RESULT_NOISE, at any depth."""
    if isinstance(value, list):
        return [for_model(item) for item in value]
    if isinstance(value, dict):
        return {k: for_model(v) for k, v in value.items() if k not in _RESULT_NOISE}
    return value


def compact_schema(schema: Any) -> Any:
    """The same input schema with fewer tokens: no titles or length limits, which the server
    enforces anyway, no empty defaults, and "X or null" written as X, since leaving an optional
    field out means the same."""
    if isinstance(schema, list):
        return [compact_schema(item) for item in schema]
    if not isinstance(schema, dict):
        return schema
    options = schema.get("anyOf")
    if isinstance(options, list) and len(options) == 2 and {"type": "null"} in options:
        kept = next(option for option in options if option != {"type": "null"})
        merged = {**kept, **{k: v for k, v in schema.items() if k != "anyOf"}}
        return compact_schema(merged)
    return {
        key: compact_schema(value)
        for key, value in schema.items()
        if key not in _SCHEMA_NOISE and not (key == "default" and value in (None, "", []))
    }


def _assistant_message(text: str, calls: list[ToolCall]) -> dict[str, Any]:
    return {
        "role": "assistant",
        "content": text or None,
        "tool_calls": [
            {
                "id": call.id,
                "type": "function",
                "function": {"name": call.name, "arguments": call.arguments},
            }
            for call in calls
        ],
    }


def _replay(history: list[StoredMessage]) -> list[dict[str, Any]]:
    """Earlier turns for the model. Recent ones keep their tool calls, so it can refer back."""
    replies = [i for i, message in enumerate(history) if message.role == MessageRole.ASSISTANT]
    detailed = set(replies[-DETAILED_TURNS:])
    messages: list[dict[str, Any]] = []
    for index, message in enumerate(history):
        if message.role == MessageRole.USER:
            messages.append({"role": "user", "content": message.content})
            continue
        if index in detailed:
            for step in message.tool_trace or []:
                calls = step.get("calls") or []
                if not calls:
                    continue
                messages.append(
                    _assistant_message(
                        step.get("text", ""),
                        [ToolCall(c["id"], c["name"], c["arguments"]) for c in calls],
                    )
                )
                messages += [
                    {"role": "tool", "tool_call_id": c["id"], "content": c["result"]} for c in calls
                ]
        messages.append({"role": "assistant", "content": message.content})
    return messages


def summarize(name: str, arguments: dict[str, Any], result: _Result) -> str:
    """One readable line for the tool trace in the web app."""
    if result.is_error:
        try:
            return str(json.loads(result.text).get("message", "The call failed."))
        except (json.JSONDecodeError, AttributeError):
            return "The call failed."
    output = result.structured or {}
    if name == "search_restaurants":
        dishes = sum(r.get("matching_count", 0) for r in output.get("restaurants", []))
        found = f"{len(output.get('restaurants', []))} restaurants, {dishes} matching dishes"
        query = arguments.get("query")
        return f"Searched for {query!r}: {found}" if query else f"Searched: {found}"
    if name == "get_menu":
        restaurant = output.get("restaurant") or {}
        return f"Read the menu of {restaurant.get('name', 'a restaurant')}"
    if name == "get_usual":
        return f"Looked at past orders: {len(output.get('dishes', []))} usual dishes"
    if name in CART_TOOLS or name == "view_cart":
        items = sum(item.get("quantity", 0) for item in output.get("items", []))
        return f"Cart: {items} items, ₹{output.get('total', 0)}"
    if name == "preview_order":
        return f"Previewed the order: ₹{output.get('total')}, about {output.get('eta_minutes')} min"
    if name == "place_order":
        if output.get("status") == "placed":
            return f"Placed order {(output.get('order') or {}).get('id', '')}"
        return "Needs one more confirmation"
    if name == "track_order":
        return f"Order status: {(output.get('order') or {}).get('status')}"
    if name == "cancel_order":
        return "Cancelled the order"
    return f"Ran {name}"
