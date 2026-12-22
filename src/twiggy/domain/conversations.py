"""Genie conversations: messages, tool traces and the one confirmation awaiting a yes."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from twiggy.db import reading
from twiggy.db.models import Conversation, Message
from twiggy.domain.errors import DomainError, conversation_not_found
from twiggy.domain.types import MessageRole

HISTORY_LIMIT = 20  # Sent to the model.
SHOWN_LIMIT = 50  # Shown in the web app.


@dataclass(frozen=True)
class StoredMessage:
    id: int
    role: MessageRole
    content: str
    tool_trace: list[dict[str, Any]] | None
    created_at: datetime


@dataclass(frozen=True)
class TurnStart:
    conversation_id: UUID
    is_new: bool
    # The confirmation shown in the last reply. It is cleared as the turn starts, so it can be
    # used by this message only: a "yes" to any later question does not count.
    pending_confirmation_id: str | None
    history: list[StoredMessage]


async def start_turn(
    engine: AsyncEngine, user_id: UUID, conversation_id: UUID | None, text: str
) -> TurnStart:
    async with engine.begin() as connection:
        if conversation_id is None:
            conversation_id = (
                await connection.execute(
                    insert(Conversation).values(user_id=user_id).returning(Conversation.id)
                )
            ).scalar_one()
            pending, is_new = None, True
        else:
            found = (
                await connection.execute(
                    select(Conversation.pending_confirmation_id)
                    .where(Conversation.id == conversation_id, Conversation.user_id == user_id)
                    .with_for_update()
                )
            ).one_or_none()
            if found is None:
                raise DomainError(conversation_not_found())
            pending, is_new = found.pending_confirmation_id, False
            await connection.execute(
                update(Conversation)
                .where(Conversation.id == conversation_id)
                .values(pending_confirmation_id=None)
            )
        rows = await connection.execute(
            select(
                Message.id, Message.role, Message.content, Message.tool_trace, Message.created_at
            )
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.id.desc())
            .limit(HISTORY_LIMIT)
        )
        history = [StoredMessage(*row) for row in reversed(rows.all())]
        await connection.execute(
            insert(Message).values(
                conversation_id=conversation_id, role=MessageRole.USER, content=text
            )
        )
    return TurnStart(conversation_id, is_new, pending, history)


async def finish_turn(
    engine: AsyncEngine,
    conversation_id: UUID,
    content: str,
    tool_trace: list[dict[str, Any]],
    usage: dict[str, Any],
    pending_confirmation_id: str | None,
) -> int:
    async with engine.begin() as connection:
        message_id = (
            await connection.execute(
                insert(Message)
                .values(
                    conversation_id=conversation_id,
                    role=MessageRole.ASSISTANT,
                    content=content,
                    tool_trace=tool_trace or None,
                    usage=usage or None,
                )
                .returning(Message.id)
            )
        ).scalar_one()
        await connection.execute(
            update(Conversation)
            .where(Conversation.id == conversation_id)
            .values(pending_confirmation_id=pending_confirmation_id)
        )
    found: int = message_id
    return found


# --- Reading back, for the web app


class TraceStep(BaseModel):
    name: str
    ok: bool
    summary: str


class MessageView(BaseModel):
    id: int
    role: MessageRole
    content: str
    created_at: datetime
    trace: list[TraceStep] = Field(description="The tools a reply used, in order.")
    preview: dict[str, Any] | None = Field(
        None, description="The preview card still awaiting a confirmation, on the last reply."
    )


class ConversationView(BaseModel):
    id: UUID
    awaiting_confirmation: bool
    messages: list[MessageView] = Field(description="The most recent messages, oldest first.")


def _trace(
    tool_trace: list[dict[str, Any]] | None,
) -> tuple[list[TraceStep], dict[str, Any] | None]:
    steps: list[TraceStep] = []
    card: dict[str, Any] | None = None
    for step in tool_trace or []:
        for call in step.get("calls") or []:
            name = str(call.get("name", ""))
            ok = not call.get("is_error")
            steps.append(TraceStep(name=name, ok=ok, summary=call.get("summary") or f"Ran {name}"))
            if call.get("card") is not None:
                card = call["card"]
    return steps, card


async def latest_conversation(
    engine: AsyncEngine, user_id: UUID, limit: int = SHOWN_LIMIT
) -> ConversationView | None:
    """The user's most recent conversation, so a reloaded page can carry on where it was."""
    async with reading(engine) as connection:
        found = (
            await connection.execute(
                select(Conversation.id, Conversation.pending_confirmation_id)
                .where(Conversation.user_id == user_id)
                .order_by(Conversation.created_at.desc(), Conversation.id)
                .limit(1)
            )
        ).one_or_none()
        if found is None:
            return None
        rows = (
            await connection.execute(
                select(
                    Message.id,
                    Message.role,
                    Message.content,
                    Message.tool_trace,
                    Message.created_at,
                )
                .where(Message.conversation_id == found.id)
                .order_by(Message.id.desc())
                .limit(limit)
            )
        ).all()
    awaiting = found.pending_confirmation_id is not None
    messages: list[MessageView] = []
    for row in reversed(rows):
        trace, card = _trace(row.tool_trace)
        messages.append(
            MessageView(
                id=row.id,
                role=row.role,
                content=row.content,
                created_at=row.created_at,
                trace=trace,
                preview=card,
            )
        )
    # Only the card from the last reply can still be confirmed.
    last_reply = next((m for m in reversed(messages) if m.role == MessageRole.ASSISTANT), None)
    for message in messages:
        if message is not last_reply or not awaiting:
            message.preview = None
    return ConversationView(id=found.id, awaiting_confirmation=awaiting, messages=messages)
