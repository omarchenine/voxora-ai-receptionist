"""Conversation, message and agent-trace schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import (
    ConversationChannel,
    ConversationStatus,
    MessageRole,
    ToolCallStatus,
)


class ToolCallRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tool_name: str
    arguments: dict[str, Any] | None
    result: dict[str, Any] | None
    status: ToolCallStatus
    error: str | None
    created_at: datetime


class MessageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    role: MessageRole
    content: str
    created_at: datetime


class ConversationSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    channel: ConversationChannel
    status: ConversationStatus
    summary: str | None
    started_at: datetime
    ended_at: datetime | None
    customer_id: uuid.UUID | None
    customer_name: str | None = None
    message_count: int = 0
    tool_call_count: int = 0
    last_message_at: datetime | None = None


class ConversationDetail(BaseModel):
    id: uuid.UUID
    channel: ConversationChannel
    status: ConversationStatus
    summary: str | None
    started_at: datetime
    ended_at: datetime | None
    customer_id: uuid.UUID | None
    customer_name: str | None = None
    customer_phone: str | None = None
    customer_email: str | None = None
    messages: list[MessageRead] = Field(default_factory=list)
    tool_calls: list[ToolCallRead] = Field(default_factory=list)


class AgentChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    conversation_id: uuid.UUID | None = None


class AgentToolTrace(BaseModel):
    """Operational tool activity for the current turn (no chain-of-thought)."""

    tool_name: str
    arguments: dict[str, Any] | None = None
    result: dict[str, Any] | None = None
    status: ToolCallStatus
    error: str | None = None


class AgentChatResponse(BaseModel):
    conversation_id: uuid.UUID | None = None
    reply: str
    escalated: bool = False
    tool_calls: list[AgentToolTrace] = Field(default_factory=list)
