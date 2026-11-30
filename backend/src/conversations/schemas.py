from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ConversationMessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    role: Literal["user", "assistant"]
    content: str
    properties: list[dict[str, Any]] | None = None
    created_at: datetime


class ConversationSummary(BaseModel):
    id: UUID
    title: str
    created_at: datetime
    updated_at: datetime
    message_count: int


class ConversationDetail(ConversationSummary):
    messages: list[ConversationMessageResponse]


class ConversationList(BaseModel):
    data: list[ConversationSummary]
    meta: dict[str, Any]


class ConversationDetailEnvelope(BaseModel):
    data: ConversationDetail
