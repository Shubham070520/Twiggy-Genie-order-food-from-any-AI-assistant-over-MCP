"""POST /api/chat: one Genie turn, streamed as server-sent events.

Events: text_delta, tool_start, tool_result, cart_updated, preview, done and error. A comment
line is sent when nothing has happened for a while, so proxies keep the stream open.
"""

import json
from collections.abc import AsyncIterator
from typing import Self
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, model_validator

from twiggy.agent.runtime import Event, Genie, TurnInProgress
from twiggy.api.auth import CallerDep, ShopDep, limiter, limits
from twiggy.domain import conversations
from twiggy.domain.conversations import ConversationView

router = APIRouter(prefix="/api")
MAX_MESSAGE = 2000


class ChatRequest(BaseModel):
    conversation_id: UUID | None = Field(
        None, description="Leave out to start a new conversation, which forgets stated limits."
    )
    message: str = Field("", max_length=MAX_MESSAGE)
    confirm: bool = Field(False, description="The user pressed Confirm on the preview card.")

    @model_validator(mode="after")
    def _says_something(self) -> Self:
        if not self.message.strip() and not self.confirm:
            raise ValueError("send a message, or confirm")
        return self


class LatestConversation(BaseModel):
    conversation: ConversationView | None
    replying: bool = Field(description="A reply is still being written. Ask again shortly.")
    chat_available: bool


def _sse(event: Event | None) -> str:
    if event is None:
        return ": still working\n\n"
    return f"event: {event.type}\ndata: {json.dumps(event.data, ensure_ascii=False)}\n\n"


async def _stream(events: AsyncIterator[Event | None]) -> AsyncIterator[str]:
    async for event in events:
        yield _sse(event)


@router.post(
    "/chat",
    tags=["chat"],
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {}}}},
)
async def chat(body: ChatRequest, caller: CallerDep, request: Request) -> StreamingResponse:
    genie: Genie | None = request.app.state.genie
    if genie is None:
        raise HTTPException(503, "Chat is not available: the server has no model configured.")
    limiter(request).hit(f"chat:{caller.user_id}", limits(request).chat_per_user)
    message = body.message.strip() or "Confirm"
    try:
        turn = await genie.start(caller.user_id, body.conversation_id, message, body.confirm)
    except TurnInProgress:
        raise HTTPException(
            409, "A reply is still being written. Wait for it to finish, then send again."
        ) from None
    return StreamingResponse(
        _stream(genie.run(turn, caller.token)),
        media_type="text/event-stream",
        headers={"cache-control": "no-store", "x-accel-buffering": "no"},
    )


@router.get("/conversations/latest", tags=["chat"])
async def latest_conversation(
    caller: CallerDep, shop: ShopDep, request: Request
) -> LatestConversation:
    """The most recent conversation, so a reloaded page loses nothing."""
    genie: Genie | None = request.app.state.genie
    return LatestConversation(
        conversation=await conversations.latest_conversation(shop.engine, caller.user_id),
        replying=genie is not None and genie.is_replying(caller.user_id),
        chat_available=genie is not None,
    )
