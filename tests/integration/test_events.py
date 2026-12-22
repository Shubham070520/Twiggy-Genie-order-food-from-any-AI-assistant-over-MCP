"""GET /api/events: each user hears only about their own orders."""

import asyncio
from datetime import UTC, datetime
from uuid import uuid4

from fastapi import FastAPI

from tests.integration.api_client import build_app, client, running
from twiggy.api.events import order_stream
from twiggy.domain.shop import OrderChange, OrderEvents
from twiggy.domain.types import OrderStatus


async def test_the_events_stream_needs_a_signed_in_user(seeded_database_url: str) -> None:
    app: FastAPI = build_app(seeded_database_url)
    async with running(app), client(app) as anyone:
        response = await anyone.get("/api/events")
    assert response.status_code == 401


async def test_order_changes_reach_only_their_owner() -> None:
    events = OrderEvents()
    me, someone_else = uuid4(), uuid4()
    gone = asyncio.Event()

    async def disconnected() -> bool:
        return gone.is_set()

    stream = order_stream(events, me, disconnected, heartbeat_seconds=0.05)
    assert "event: ready" in await anext(stream)

    order = uuid4()
    at = datetime(2026, 12, 22, 10, 0, tzinfo=UTC)
    events.publish([OrderChange(someone_else, uuid4(), OrderStatus.ACCEPTED, at)])
    events.publish([OrderChange(me, order, OrderStatus.ACCEPTED, at)])
    message = await anext(stream)
    assert message.startswith("event: order_updated\n")
    assert f'"order_id": "{order}"' in message
    assert '"status": "ACCEPTED"' in message

    # With nothing to say, it keeps the connection open; once the reader leaves, it stops.
    assert (await anext(stream)).startswith(":")
    gone.set()
    remaining = [piece async for piece in stream]
    assert remaining == []
    assert events.subscribers(me) == 0
