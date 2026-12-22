"""GET /api/events: the signed-in user's order updates, as server-sent events.

Events: ready when the stream opens, then order_updated with the order id, status and time.
A comment line is sent when nothing has happened for a while, so proxies keep the stream
open. After a reconnect the client refetches what it shows, since events can be missed.
"""

import asyncio
import json
from collections.abc import AsyncIterator, Awaitable, Callable
from uuid import UUID

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from twiggy.api.auth import CallerDep, ShopDep
from twiggy.domain.shop import OrderEvents

router = APIRouter(prefix="/api")
HEARTBEAT_SECONDS = 15.0


async def order_stream(
    events: OrderEvents,
    user_id: UUID,
    disconnected: Callable[[], Awaitable[bool]],
    heartbeat_seconds: float = HEARTBEAT_SECONDS,
) -> AsyncIterator[str]:
    with events.subscribe(user_id) as queue:
        # Tells the client the stream is live, and how long to wait before reconnecting.
        yield "retry: 3000\nevent: ready\ndata: {}\n\n"
        while not await disconnected():
            try:
                change = await asyncio.wait_for(queue.get(), heartbeat_seconds)
            except TimeoutError:
                yield ": still here\n\n"
                continue
            data = {
                "order_id": str(change.order_id),
                "status": change.status.value,
                "at": change.at.isoformat(),
            }
            yield f"event: order_updated\ndata: {json.dumps(data)}\n\n"


@router.get(
    "/events",
    tags=["orders"],
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {}}}},
)
async def events(caller: CallerDep, shop: ShopDep, request: Request) -> StreamingResponse:
    return StreamingResponse(
        order_stream(shop.events, caller.user_id, request.is_disconnected),
        media_type="text/event-stream",
        headers={"cache-control": "no-store", "x-accel-buffering": "no"},
    )
