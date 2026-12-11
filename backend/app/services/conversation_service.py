"""Conversation, message and agent-trace persistence.

Conversations are stored per business. When a business disables conversation
history, nothing is written here (see :func:`history_enabled`); the agent still
answers, it simply does not persist the transcript.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.account import Business, BusinessSettings
from app.models.conversation import AgentToolCall, Conversation, ConversationMessage
from app.models.customer import Customer
from app.models.enums import (
    ConversationChannel,
    ConversationStatus,
    MessageRole,
    ToolCallStatus,
)


def history_enabled(db: Session, business_id: uuid.UUID) -> bool:
    settings = db.execute(
        select(BusinessSettings).where(BusinessSettings.business_id == business_id)
    ).scalar_one_or_none()
    return True if settings is None else settings.conversation_history_enabled


def create_conversation(
    db: Session,
    business: Business,
    *,
    channel: ConversationChannel = ConversationChannel.WEB_CHAT,
    customer: Customer | None = None,
) -> Conversation:
    conversation = Conversation(
        business_id=business.id,
        customer_id=customer.id if customer else None,
        channel=channel,
        status=ConversationStatus.ACTIVE,
    )
    db.add(conversation)
    db.commit()
    db.refresh(conversation)
    return conversation


def get_conversation(
    db: Session, business_id: uuid.UUID, conversation_id: uuid.UUID
) -> Conversation | None:
    return db.execute(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.business_id == business_id,
        )
    ).scalar_one_or_none()


def add_message(
    db: Session, conversation: Conversation, role: MessageRole, content: str
) -> ConversationMessage:
    message = ConversationMessage(
        conversation_id=conversation.id, role=role, content=content
    )
    db.add(message)
    db.commit()
    db.refresh(message)
    return message


def recent_messages(
    db: Session, conversation_id: uuid.UUID, *, limit: int = 20
) -> list[ConversationMessage]:
    rows = list(
        db.execute(
            select(ConversationMessage)
            .where(ConversationMessage.conversation_id == conversation_id)
            .order_by(ConversationMessage.created_at.desc(), ConversationMessage.id.desc())
            .limit(limit)
        ).scalars()
    )
    rows.reverse()
    return rows


def record_tool_call(
    db: Session,
    conversation: Conversation | None,
    *,
    tool_name: str,
    arguments: dict[str, Any] | None,
    result: dict[str, Any] | None,
    status: ToolCallStatus = ToolCallStatus.SUCCESS,
    error: str | None = None,
    message_id: uuid.UUID | None = None,
) -> AgentToolCall | None:
    if conversation is None:
        return None
    call = AgentToolCall(
        conversation_id=conversation.id,
        message_id=message_id,
        tool_name=tool_name,
        arguments=arguments,
        result=result,
        status=status,
        error=error,
    )
    db.add(call)
    db.commit()
    db.refresh(call)
    return call


def list_conversations(
    db: Session,
    business_id: uuid.UUID,
    *,
    conversation_status: ConversationStatus | None = None,
    channel: ConversationChannel | None = None,
    limit: int = 50,
) -> list[Conversation]:
    stmt = select(Conversation).where(Conversation.business_id == business_id)
    if conversation_status is not None:
        stmt = stmt.where(Conversation.status == conversation_status)
    if channel is not None:
        stmt = stmt.where(Conversation.channel == channel)
    return list(
        db.execute(stmt.order_by(Conversation.started_at.desc()).limit(limit)).scalars()
    )


def summarize(
    db: Session, business_id: uuid.UUID, conversations: list[Conversation]
) -> list[dict]:
    """Attach customer name, message counts and last activity to conversations."""
    if not conversations:
        return []
    ids = [c.id for c in conversations]
    message_counts = dict(
        db.execute(
            select(ConversationMessage.conversation_id, func.count())
            .where(ConversationMessage.conversation_id.in_(ids))
            .group_by(ConversationMessage.conversation_id)
        ).all()
    )
    tool_counts = dict(
        db.execute(
            select(AgentToolCall.conversation_id, func.count())
            .where(AgentToolCall.conversation_id.in_(ids))
            .group_by(AgentToolCall.conversation_id)
        ).all()
    )
    last_message = dict(
        db.execute(
            select(
                ConversationMessage.conversation_id,
                func.max(ConversationMessage.created_at),
            )
            .where(ConversationMessage.conversation_id.in_(ids))
            .group_by(ConversationMessage.conversation_id)
        ).all()
    )
    customer_ids = {c.customer_id for c in conversations if c.customer_id}
    customers = (
        {
            c.id: c
            for c in db.execute(
                select(Customer).where(Customer.id.in_(customer_ids))
            ).scalars()
        }
        if customer_ids
        else {}
    )

    out: list[dict] = []
    for conversation in conversations:
        customer = customers.get(conversation.customer_id) if conversation.customer_id else None
        out.append(
            {
                "id": conversation.id,
                "channel": conversation.channel,
                "status": conversation.status,
                "summary": conversation.summary,
                "started_at": conversation.started_at,
                "ended_at": conversation.ended_at,
                "customer_id": conversation.customer_id,
                "customer_name": customer.name if customer else None,
                "message_count": message_counts.get(conversation.id, 0),
                "tool_call_count": tool_counts.get(conversation.id, 0),
                "last_message_at": last_message.get(conversation.id),
            }
        )
    return out


def detail(db: Session, conversation: Conversation) -> dict:
    """Full transcript plus operational tool-call trace for a conversation."""
    messages = list(
        db.execute(
            select(ConversationMessage)
            .where(ConversationMessage.conversation_id == conversation.id)
            .order_by(ConversationMessage.created_at, ConversationMessage.id)
        ).scalars()
    )
    tool_calls = list(
        db.execute(
            select(AgentToolCall)
            .where(AgentToolCall.conversation_id == conversation.id)
            .order_by(AgentToolCall.created_at, AgentToolCall.id)
        ).scalars()
    )
    customer = (
        db.get(Customer, conversation.customer_id) if conversation.customer_id else None
    )
    return {
        "id": conversation.id,
        "channel": conversation.channel,
        "status": conversation.status,
        "summary": conversation.summary,
        "started_at": conversation.started_at,
        "ended_at": conversation.ended_at,
        "customer_id": conversation.customer_id,
        "customer_name": customer.name if customer else None,
        "customer_phone": customer.phone if customer else None,
        "customer_email": customer.email if customer else None,
        "messages": messages,
        "tool_calls": tool_calls,
    }


def end_conversation(
    db: Session,
    conversation: Conversation,
    *,
    conversation_status: ConversationStatus = ConversationStatus.ENDED,
) -> Conversation:
    if conversation.status == ConversationStatus.ACTIVE:
        conversation.status = conversation_status
        conversation.ended_at = func.now()
    db.commit()
    db.refresh(conversation)
    return conversation
