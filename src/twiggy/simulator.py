"""Moves orders along as a kitchen and a rider would.

All state is in the database, so a restart picks up where it left off. The simulator sleeps until
the next step is due, and makes no queries while no order is active, so Neon can sleep too.
"""

import asyncio
from contextlib import suppress

import structlog

from twiggy.domain.orders import advance, next_due
from twiggy.domain.shop import Shop

log = structlog.get_logger()

_FIRST_RETRY_SECONDS = 5.0
_LONGEST_RETRY_SECONDS = 60.0
# Long sleeps are split, in case the computer's clock is adjusted or it is suspended.
_LONGEST_SLEEP_SECONDS = 300.0


async def _advance_due(shop: Shop) -> float | None:
    """Applies due steps. Returns the seconds until the next one, or None if there is none."""
    while (due := await next_due(shop)).order_ids:
        failure: Exception | None = None
        for order_id in due.order_ids:
            try:
                await advance(shop, order_id)
            except Exception as error:
                # One broken order must not hold up the rest.
                failure = error
        if failure:
            raise failure
    return due.seconds


async def run(shop: Shop) -> None:
    """Runs until cancelled."""
    retry = _FIRST_RETRY_SECONDS
    while True:
        # Cleared before looking, so an order placed during the query is not missed.
        shop.events.activity.clear()
        try:
            wait = await _advance_due(shop)
            retry = _FIRST_RETRY_SECONDS
        except Exception as error:
            log.error("order simulator failed; will retry", error=type(error).__name__)
            await asyncio.sleep(retry)
            retry = min(retry * 2, _LONGEST_RETRY_SECONDS)
            continue
        if wait is not None:
            wait = min(max(wait, 0), _LONGEST_SLEEP_SECONDS)
        with suppress(TimeoutError):
            async with asyncio.timeout(wait):
                await shop.events.activity.wait()
