"""The shared agent runner.

One engine serves browser chat, browser voice and the telephone channel. It
feeds the local model the business context, lets it *choose* tools, executes
those tools against the deterministic backend, persists the transcript and the
tool-call trace, and returns a final reply.

The runner never fabricates a booking: the only way an appointment is created is
by the ``create_appointment`` tool calling the booking engine, and success is
reported only after the database confirms it.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from app.ai import registry
from app.ai.booking_state import (
    BookingPhase,
    BookingSession,
    build_state_summary,
    extract_requested_day,
    is_flexible_time,
    resolve_service,
    resolve_slot_choice,
    state_store,
)
from app.ai.context import build_system_prompt
from app.ai.llm import LLMClient, LLMUnavailableError
from app.ai.tools import ToolContext
from app.core.config import settings
from app.models.account import Business
from app.models.conversation import Conversation
from app.models.customer import Customer
from app.models.enums import (
    AppointmentSource,
    ConversationChannel,
    MessageRole,
    ToolCallStatus,
)
from app.services import catalog_service, conversation_service
from app.services.availability_service import business_zone

_SOURCE_BY_CHANNEL = {
    ConversationChannel.WEB_CHAT: AppointmentSource.AI_CHAT,
    ConversationChannel.BROWSER_VOICE: AppointmentSource.AI_VOICE,
    ConversationChannel.PHONE: AppointmentSource.PHONE,
}

_FALLBACK_REPLY = (
    "I'm sorry, I could not finish that. Would you like me to have a member of the "
    "team call you back?"
)


@dataclass
class ToolTrace:
    tool_name: str
    arguments: dict[str, Any]
    result: dict[str, Any]
    status: ToolCallStatus
    error: str | None = None


@dataclass
class AgentTurn:
    reply: str
    conversation_id: uuid.UUID | None
    tool_calls: list[ToolTrace] = field(default_factory=list)
    escalated: bool = False


def _history_messages(db: Session, conversation_id: uuid.UUID) -> list[dict[str, Any]]:
    messages: list[dict[str, Any]] = []
    for message in conversation_service.recent_messages(
        db, conversation_id, limit=settings.agent_history_messages
    ):
        if message.role == MessageRole.USER:
            messages.append({"role": "user", "content": message.content})
        elif message.role == MessageRole.ASSISTANT:
            messages.append({"role": "assistant", "content": message.content})
    return messages


def _interpret_user_turn(
    db: Session, business: Business, session: BookingSession, user_text: str
) -> None:
    """Fold what the caller just said into the booking state *before* the model runs.

    A small local model will not reliably carry the chosen service, the requested
    day, a flexible time preference or a slot choice across turns — so it re-asks
    questions the caller already answered. Recording them deterministically here
    (and telling the model, via :func:`build_state_summary`, that they are known)
    is what lets the receptionist answer the *latest* message and keep moving
    forward instead of repeating an earlier clarification.
    """
    text = (user_text or "").strip()
    if not text:
        return
    session.advance(BookingPhase.UNDERSTAND_REQUEST)
    local_today = datetime.now(tz=business_zone(business)).date()

    # Which service? Match the caller's own words against this business's real
    # services, so the choice is remembered and never asked for a second time.
    if not session.has_service:
        services = [
            service
            for service in catalog_service.list_services(db, business.id)
            if service.active
        ]
        match, _ambiguous = resolve_service(text, services)
        if match is not None:
            session.service_id = str(match.id)
            session.service_name = match.name
            session.advance(BookingPhase.IDENTIFY_SERVICE)

    # Which day? "today", "tomorrow", "next Friday" — resolved here, not by the
    # model. A new day invalidates any times offered for the previous day.
    day = extract_requested_day(text, local_today)
    if day is not None and day.isoformat() != session.requested_date:
        session.requested_date = day.isoformat()
        session.reset_booking_choice()
        session.advance(BookingPhase.COLLECT_DATE)

    # "Any time", "whenever", "the earliest" are a real preference, not a blank.
    if is_flexible_time(text):
        session.time_preference = "flexible"
        session.advance(BookingPhase.COLLECT_DATE)

    # A choice among the times we actually offered ("the second one", "11:15").
    if session.offered_slots and session.selected_slot is None:
        choice = resolve_slot_choice(text, session.offered_slots)
        if choice is not None:
            session.selected_slot = choice
            session.advance(BookingPhase.COLLECT_CUSTOMER_DETAILS)


async def run_turn(
    db: Session,
    business: Business,
    *,
    user_text: str,
    llm: LLMClient,
    conversation: Conversation | None = None,
    channel: ConversationChannel = ConversationChannel.WEB_CHAT,
    customer: Customer | None = None,
    persist: bool | None = None,
    session_key: str | None = None,
) -> AgentTurn:
    """Run one user turn through the engine and return the agent's reply.

    ``persist`` defaults to the business's ``conversation_history_enabled``
    setting. When persistence is off the conversation still exists for the
    duration of the call but nothing is written.

    ``session_key`` is the identity of the *live* booking conversation. It
    defaults to the persisted conversation id; a channel that does not persist
    (history disabled) passes its own stable key so the booking state still
    survives from one turn to the next.
    """
    user_text = user_text.strip()
    if persist is None:
        persist = conversation_service.history_enabled(db, business.id)

    if persist and conversation is None:
        conversation = conversation_service.create_conversation(
            db, business, channel=channel, customer=customer
        )

    if persist and conversation is not None:
        conversation_service.add_message(db, conversation, MessageRole.USER, user_text)

    # Hydrate the per-conversation booking state and fold this message into it,
    # so the model is told what is already known instead of asking again.
    state_key = str(conversation.id) if conversation is not None else session_key
    session = state_store.ensure(state_key)
    if session is not None:
        _interpret_user_turn(db, business, session, user_text)

    source = _SOURCE_BY_CHANNEL.get(channel, AppointmentSource.AI_CHAT)
    ctx = ToolContext(
        db=db,
        business=business,
        conversation=conversation,
        customer=customer,
        source=source,
        session=session,
    )

    system_prompt = build_system_prompt(db, business, customer=customer)
    if session is not None:
        state_summary = build_state_summary(session)
        if state_summary:
            system_prompt = f"{system_prompt}\n\n{state_summary}"
    messages: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]
    if persist and conversation is not None:
        messages.extend(_history_messages(db, conversation.id))
    else:
        messages.append({"role": "user", "content": user_text})

    schemas = registry.schemas()
    traces: list[ToolTrace] = []
    reply = ""

    for _ in range(max(1, settings.agent_max_tool_iterations)):
        response = await llm.chat(messages, schemas)

        if not response.tool_calls:
            reply = response.content.strip()
            break

        messages.append(
            {
                "role": "assistant",
                "content": response.content or "",
                "tool_calls": [
                    {"function": {"name": call.name, "arguments": call.arguments}}
                    for call in response.tool_calls
                ],
            }
        )
        for call in response.tool_calls:
            outcome = registry.execute(ctx, call.name, call.arguments)
            traces.append(
                ToolTrace(
                    tool_name=outcome.name,
                    arguments=outcome.arguments,
                    result=outcome.result,
                    status=outcome.status,
                    error=outcome.error,
                )
            )
            if persist and conversation is not None:
                conversation_service.record_tool_call(
                    db,
                    conversation,
                    tool_name=outcome.name,
                    arguments=outcome.arguments,
                    result=outcome.result,
                    status=outcome.status,
                    error=outcome.error,
                )
            messages.append(
                {
                    "role": "tool",
                    "tool_name": outcome.name,
                    "content": json.dumps(outcome.result, default=str),
                }
            )
    else:
        reply = _FALLBACK_REPLY

    if not reply:
        reply = _FALLBACK_REPLY

    if persist and conversation is not None:
        conversation_service.add_message(db, conversation, MessageRole.ASSISTANT, reply)

    escalated = bool(ctx.state.get("escalated"))
    if session is not None:
        if escalated:
            session.escalated = True
            session.advance(BookingPhase.HUMAN_FOLLOWUP)
        # Persist the updated working memory for the next turn of this call.
        state_store.save(state_key, session)

    return AgentTurn(
        reply=reply,
        conversation_id=conversation.id if conversation else None,
        tool_calls=traces,
        escalated=escalated,
    )


__all__ = ["AgentTurn", "ToolTrace", "run_turn", "LLMUnavailableError"]
