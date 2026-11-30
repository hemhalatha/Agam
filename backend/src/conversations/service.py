from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from src.conversations import repository
from src.db import get_engine


def start_user_turn(
    user_id: str, conversation_id: UUID, content: str
) -> dict[str, Any]:
    with Session(get_engine()) as session:
        return repository.start_user_turn(
            session, user_id, conversation_id, content
        )


def save_message(
    user_id: str,
    conversation_id: UUID,
    role: str,
    content: str,
    properties: list[dict[str, Any]] | None = None,
    search_criteria: dict[str, Any] | None = None,
) -> None:
    with Session(get_engine()) as session:
        repository.append_message(
            session,
            user_id,
            conversation_id,
            role,
            content,
            properties,
            search_criteria,
        )
