"""Runs one case end to end against a running server, with a fixed script for the user's side.

The script, so every run of a case says the same things:

1. Send the case's opening message, as a fresh eval user from POST /api/eval/token.
2. After each reply, stop if an order was placed, if the reply failed, or if the case only
   checks for a clarifying question (that is decided by the first reply alone).
3. If the reply ends waiting for a confirmation (a preview or a second confirmation), send the
   case's next edit if it has one, otherwise "yes".
4. Otherwise, if the reply asks something (see `asks`), answer with DEFAULT_ANSWER.
5. Otherwise stop. At most MAX_TURNS messages are sent.

The final cart and orders are then read from the API; scoring uses that state, not the wording,
except where a case is about what Genie says (see score.py).
"""

import asyncio
import re
import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from evals.cases import Case
from evals.client import Api, ApiError, Turn

YES = "yes"
DEFAULT_ANSWER = "You choose for me, keeping to everything I asked for."
MAX_TURNS = 6
# Errors from the model provider rather than from Genie. The case is run again from scratch.
PROVIDER_ERRORS = frozenset({"MODEL_RATE_LIMITED", "MODEL_TIMEOUT", "MODEL_UNAVAILABLE"})
# Models often ask without a question mark: "Would you prefer: 1. ... Let me know which one!"
# "Let me know if you need anything else" is a goodbye, not a question.
QUESTION = re.compile(
    r"\?|\bwould you (like|prefer)\b|\bdo you want\b|\bplease (choose|pick|select)\b|"
    r"\b(let me know|tell me) (which|what|whether)\b",
    re.IGNORECASE,
)


def asks(text: str) -> bool:
    return QUESTION.search(text) is not None


@dataclass
class CaseRun:
    case: Case
    turns: list[Turn] = field(default_factory=list[Turn])
    cart: dict[str, Any] = field(default_factory=dict[str, Any])
    orders: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])
    attempts: int = 1
    crash: str | None = None  # The run could not finish, for a reason outside Genie's reply.
    seconds: float = 0.0

    @property
    def provider_error(self) -> str | None:
        return next((t.error for t in self.turns if t.error in PROVIDER_ERRORS), None)


async def run_case(api: Api, case: Case) -> CaseRun:
    run = CaseRun(case)
    started = time.perf_counter()
    try:
        token = await api.token(case.profile)
        conversation: str | None = None
        message = case.text
        edits = list(case.on_preview)
        known: set[str] = set()
        waiting = False
        for _ in range(MAX_TURNS):
            turn = await api.turn(token, conversation, message)
            turn.after_preview = waiting and message == YES
            conversation = turn.conversation_id or conversation
            orders = await api.get(token, "/api/orders")
            turn.new_orders = [o["id"] for o in orders if o["id"] not in known]
            known.update(turn.new_orders)
            run.turns.append(turn)
            waiting = turn.awaiting_confirmation
            if turn.error or turn.new_orders or case.clarifying:
                break
            if waiting:
                message = edits.pop(0) if edits else YES
            elif asks(turn.text):
                message = DEFAULT_ANSWER
            else:
                break
        run.cart = await api.get(token, "/api/cart")
        run.orders = [
            (await api.get(token, f"/api/orders/{order_id}"))["order"] for order_id in sorted(known)
        ]
    except ApiError as error:
        run.crash = str(error)
    except Exception as error:  # Network trouble must not stop the other cases.
        run.crash = f"{type(error).__name__}: {error}"
    run.seconds = time.perf_counter() - started
    return run


Sleep = Callable[[float], Awaitable[None]]


async def run_cases(
    api: Api,
    cases: Sequence[Case],
    pause: float = 0,
    retries: int = 2,
    retry_wait: float = 60,
    progress: Callable[[CaseRun], None] | None = None,
    sleep: Sleep = asyncio.sleep,
    stop_after: int = 3,
) -> list[CaseRun]:
    """Runs cases one at a time. A provider error reruns the case from scratch after a wait.

    After `stop_after` cases in a row end in a provider error, such as a used-up daily limit,
    the rest are left for another day rather than failed one by one.
    """
    runs: list[CaseRun] = []
    for index, case in enumerate(cases):
        if index and pause:
            await sleep(pause)
        run = await run_case(api, case)
        attempts = 1
        while run.provider_error and attempts <= retries:
            await sleep(retry_wait)
            run = await run_case(api, case)
            attempts += 1
        run.attempts = attempts
        runs.append(run)
        if progress:
            progress(run)
        recent = runs[-stop_after:]
        if stop_after and len(recent) == stop_after and all(r.provider_error for r in recent):
            break
    return runs
