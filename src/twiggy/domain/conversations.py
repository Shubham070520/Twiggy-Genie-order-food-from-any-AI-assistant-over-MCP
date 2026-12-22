"""Genie conversations: messages, tool traces and the one confirmation awaiting a yes."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from twiggy.db.models import Conversation, Message
from twiggy.domain.errors import DomainError, conversation_not_found
from twiggy.domain.types import MessageRole

HISTORY_LIMIT = 20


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
