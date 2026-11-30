from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.conversations.models import Conversation, ConversationMessage


class ConversationNotFound(Exception):
    """The conversation does not exist or is not owned by the requester."""


def list_conversations(
    session: Session, user_id: str, limit: int, offset: int
) -> tuple[list[tuple[Conversation, int]], bool]:
    message_count = (
        select(func.count(ConversationMessage.id))
        .where(ConversationMessage.conversation_id == Conversation.id)
        .scalar_subquery()
    )
    rows = session.execute(
        select(Conversation, message_count.label("message_count"))
        .where(Conversation.user_id == user_id)
        .order_by(Conversation.updated_at.desc(), Conversation.id.desc())
        .offset(offset)
        .limit(limit + 1)
    ).all()
    return [(row[0], row[1]) for row in rows[:limit]], len(rows) > limit


def get_conversation(
    session: Session, user_id: str, conversation_id: UUID
) -> tuple[Conversation, list[ConversationMessage]] | None:
    conversation = session.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.user_id == user_id,
        )
    )
    if conversation is None:
        return None
    messages = session.scalars(
        select(ConversationMessage)
        .where(ConversationMessage.conversation_id == conversation_id)
        .order_by(ConversationMessage.created_at, ConversationMessage.id)
    ).all()
    return conversation, messages


def start_user_turn(
    session: Session, user_id: str, conversation_id: UUID, content: str
) -> dict[str, Any]:
    conversation = session.get(Conversation, conversation_id)
    if conversation is not None and conversation.user_id != user_id:
        raise ConversationNotFound

    if conversation is None:
        conversation = Conversation(
            id=conversation_id,
            user_id=user_id,
            title=" ".join(content.split())[:120] or "New chat",
            search_criteria={},
        )
        session.add(conversation)
        try:
            session.flush()
        except IntegrityError:
            session.rollback()
            conversation = session.get(Conversation, conversation_id)
            if conversation is None or conversation.user_id != user_id:
                raise ConversationNotFound

    previous_messages = session.scalars(
        select(ConversationMessage)
        .where(ConversationMessage.conversation_id == conversation_id)
        .order_by(ConversationMessage.created_at, ConversationMessage.id)
    ).all()
    context = {
        "checkpoint_id": conversation.checkpoint_id,
        "search_criteria": dict(conversation.search_criteria or {}),
        "messages": [
            {"role": message.role, "content": message.content}
            for message in previous_messages
        ],
    }
    conversation.updated_at = datetime.now(timezone.utc)
    session.add(
        ConversationMessage(
            conversation_id=conversation_id,
            role="user",
            content=content,
        )
    )
    session.commit()
    return context


def append_message(
    session: Session,
    user_id: str,
    conversation_id: UUID,
    role: str,
    content: str,
    properties: list[dict[str, Any]] | None = None,
    search_criteria: dict[str, Any] | None = None,
) -> ConversationMessage:
    if role not in {"user", "assistant"}:
        raise ValueError("Conversation messages must be user or assistant messages.")

    conversation = session.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.user_id == user_id,
        )
    )
    if conversation is None:
        raise ConversationNotFound

    if search_criteria is not None:
        conversation.search_criteria = search_criteria
    conversation.updated_at = datetime.now(timezone.utc)
    message = ConversationMessage(
        conversation_id=conversation_id,
        role=role,
        content=content,
        properties=properties,
    )
    session.add(message)
    session.commit()
    session.refresh(message)
    return message


def delete_conversation(
    session: Session, user_id: str, conversation_id: UUID
) -> bool:
    conversation = session.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.user_id == user_id,
        )
    )
    if conversation is None:
        return False
    session.execute(
        delete(ConversationMessage).where(
            ConversationMessage.conversation_id == conversation_id
        )
    )
    session.delete(conversation)
    session.commit()
    return True
