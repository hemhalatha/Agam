from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from src.conversations import repository
from src.conversations.schemas import (
    ConversationDetail,
    ConversationDetailEnvelope,
    ConversationList,
    ConversationSummary,
)
from src.db import get_database_session
from src.util.firebase_auth import get_current_firebase_user

router = APIRouter(prefix="/api/v1/conversations", tags=["conversations"])


@router.post("", response_model=ConversationDetailEnvelope, status_code=status.HTTP_201_CREATED)
def create_user_conversation(
    firebase_user: dict = Depends(get_current_firebase_user),
    session: Session = Depends(get_database_session),
):
    conversation = repository.create_conversation(session, firebase_user["uid"])
    return {
        "data": ConversationDetail(
            id=conversation.id,
            title=conversation.title,
            created_at=conversation.created_at,
            updated_at=conversation.updated_at,
            message_count=0,
            messages=[],
        )
    }


@router.get("", response_model=ConversationList)
def list_user_conversations(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    firebase_user: dict = Depends(get_current_firebase_user),
    session: Session = Depends(get_database_session),
):
    rows, has_more = repository.list_conversations(
        session, firebase_user["uid"], limit, offset
    )
    return {
        "data": [
            ConversationSummary(
                id=conversation.id,
                title=conversation.title,
                created_at=conversation.created_at,
                updated_at=conversation.updated_at,
                message_count=message_count,
            )
            for conversation, message_count in rows
        ],
        "meta": {"limit": limit, "offset": offset, "has_more": has_more},
    }


@router.get("/{conversation_id}", response_model=ConversationDetailEnvelope)
def get_user_conversation(
    conversation_id: UUID,
    firebase_user: dict = Depends(get_current_firebase_user),
    session: Session = Depends(get_database_session),
):
    stored = repository.get_conversation(
        session, firebase_user["uid"], conversation_id
    )
    if stored is None:
        if repository.conversation_exists(session, conversation_id):
            raise HTTPException(status_code=403, detail="You cannot access this conversation.")
        raise HTTPException(status_code=404, detail="Conversation not found.")

    conversation, messages = stored
    return {
        "data": ConversationDetail(
            id=conversation.id,
            title=conversation.title,
            created_at=conversation.created_at,
            updated_at=conversation.updated_at,
            message_count=len(messages),
            messages=messages,
        )
    }


@router.delete("/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_user_conversation(
    conversation_id: UUID,
    firebase_user: dict = Depends(get_current_firebase_user),
    session: Session = Depends(get_database_session),
):
    deleted = repository.delete_conversation(
        session, firebase_user["uid"], conversation_id
    )
    if not deleted:
        if repository.conversation_exists(session, conversation_id):
            raise HTTPException(status_code=403, detail="You cannot delete this conversation.")
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return Response(status_code=status.HTTP_204_NO_CONTENT)
