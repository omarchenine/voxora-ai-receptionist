"""Conversation inbox and agent-trace explorer endpoints (tenant-scoped)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.tenant import BusinessContext, get_business_context
from app.models.enums import ConversationChannel, ConversationStatus
from app.schemas.conversation import (
    ConversationDetail,
    ConversationSummary,
    MessageRead,
    ToolCallRead,
)
from app.services import conversation_service

router = APIRouter()


@router.get("", response_model=list[ConversationSummary])
def list_conversations(
    conversation_status: ConversationStatus | None = Query(default=None, alias="status"),
    channel: ConversationChannel | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    context: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> list[ConversationSummary]:
    conversations = conversation_service.list_conversations(
        db,
        context.business_id,
        conversation_status=conversation_status,
        channel=channel,
        limit=limit,
    )
    return [
        ConversationSummary.model_validate(row)
        for row in conversation_service.summarize(db, context.business_id, conversations)
    ]


@router.get("/{conversation_id}", response_model=ConversationDetail)
def get_conversation(
    conversation_id: uuid.UUID,
    context: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> ConversationDetail:
    conversation = conversation_service.get_conversation(
        db, context.business_id, conversation_id
    )
    if conversation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found"
        )
    data = conversation_service.detail(db, conversation)
    return ConversationDetail(
        id=data["id"],
        channel=data["channel"],
        status=data["status"],
        summary=data["summary"],
        started_at=data["started_at"],
        ended_at=data["ended_at"],
        customer_id=data["customer_id"],
        customer_name=data["customer_name"],
        customer_phone=data["customer_phone"],
        customer_email=data["customer_email"],
        messages=[MessageRead.model_validate(m) for m in data["messages"]],
        tool_calls=[ToolCallRead.model_validate(t) for t in data["tool_calls"]],
    )


@router.post("/{conversation_id}/end", response_model=ConversationSummary)
def end_conversation(
    conversation_id: uuid.UUID,
    context: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> ConversationSummary:
    conversation = conversation_service.get_conversation(
        db, context.business_id, conversation_id
    )
    if conversation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found"
        )
    conversation = conversation_service.end_conversation(db, conversation)
    row = conversation_service.summarize(db, context.business_id, [conversation])[0]
    return ConversationSummary.model_validate(row)
