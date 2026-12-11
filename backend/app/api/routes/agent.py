"""Public AI receptionist chat endpoint (text channel).

This is the shared agent engine exposed over HTTP. Browser voice (Phase 5) and
the telephone adapter (Phase 6) call the same :func:`app.ai.agent.run_turn`, so
every channel books through the identical deterministic engine.
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.ai.agent import run_turn
from app.ai.llm import LLMClient, LLMUnavailableError, get_llm_client
from app.core.database import get_db
from app.models.account import Business
from app.models.enums import ConversationChannel
from app.schemas.conversation import AgentChatRequest, AgentChatResponse, AgentToolTrace
from app.services import conversation_service

router = APIRouter()


def get_agent_llm() -> LLMClient:
    """FastAPI dependency so tests can inject a deterministic model."""
    return get_llm_client()


@router.post("/businesses/{slug}/agent", response_model=AgentChatResponse)
def agent_chat(
    slug: str,
    data: AgentChatRequest,
    db: Session = Depends(get_db),
    llm: LLMClient = Depends(get_agent_llm),
) -> AgentChatResponse:
    from app.api.routes.public import get_public_business

    business: Business = get_public_business(slug, db)

    conversation = None
    if data.conversation_id is not None:
        conversation = conversation_service.get_conversation(
            db, business.id, data.conversation_id
        )
        if conversation is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found"
            )

    try:
        turn = asyncio.run(
            run_turn(
                db,
                business,
                user_text=data.message,
                llm=llm,
                conversation=conversation,
                channel=ConversationChannel.WEB_CHAT,
            )
        )
    except LLMUnavailableError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "The AI receptionist is temporarily unavailable. Please try again, "
                "or use the booking form."
            ),
        ) from None

    tool_calls = [
        AgentToolTrace(
            tool_name=trace.tool_name,
            arguments=trace.arguments,
            result=trace.result,
            status=trace.status,
            error=trace.error,
        )
        for trace in turn.tool_calls
    ]

    return AgentChatResponse(
        conversation_id=turn.conversation_id,
        reply=turn.reply,
        escalated=turn.escalated,
        tool_calls=tool_calls,
    )
