"""Real-time browser voice agent — a LiveKit Agents worker.

This is the *only* new voice engine. It does not reimplement any intelligence:
the system prompt, the twelve typed tools and the booking engine all come from
the existing modules (:mod:`app.ai.context`, :mod:`app.ai.tools`,
:mod:`app.ai.registry`). The worker merely drives a LiveKit ``AgentSession`` so a
customer can talk continuously, be interrupted, and book a real appointment.

Run it (a LiveKit server must be reachable — see docker-compose and README):

    cd backend && .venv/bin/python -m app.voice.livekit_agent dev

Tenant resolution: the room name encodes the business slug
(:mod:`app.voice.rooms`), so each session is bound to exactly one tenant and the
tools can never reach another business's data.
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from typing import Any

from livekit.agents import Agent, AgentSession, JobContext, WorkerOptions, cli, stt
from livekit.agents.llm.tool_context import RawFunctionTool, function_tool
from livekit.plugins import silero
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import registry
from app.ai.agent import _interpret_user_turn
from app.ai.booking_state import BookingSession, build_state_summary, state_store
from app.ai.context import build_speech_vocabulary, build_system_prompt
from app.ai.tools import ToolContext as VoxoraToolContext
from app.core.config import settings
from app.core.database import SessionLocal
from app.models.account import Business
from app.models.conversation import Conversation
from app.models.enums import (
    AppointmentSource,
    ConversationChannel,
    ConversationStatus,
    MessageRole,
)
from app.services import conversation_service
from app.voice.livekit_plugins import VoxoraLLM, VoxoraSTT, VoxoraTTS
from app.voice.rooms import slug_from_room

logger = logging.getLogger("voxora.voice")

_GREETING_INSTRUCTIONS = (
    "Greet the caller warmly in one short sentence, say who you are, and ask how "
    "you can help. Do not read out a menu."
)

#: Data topic the worker uses to publish real per-turn speech diagnostics (the
#: browser only listens when its developer diagnostics panel is open).
_DIAG_TOPIC = "voxora.diag"

#: Appended to the shared business prompt for the spoken channel only. The web
#: chat can show markdown; a voice reply must sound like a person talking. The
#: conversational behaviour itself lives in the shared prompt.
_VOICE_STYLE = (
    "\n\nYou are speaking out loud on a live call: plain spoken sentences only, "
    "no markdown, bullet points, lists or emoji, and no reading out of ids or "
    "times as numbers. Read times the way you would say them (\"ten thirty\")."
)


def _load_business(db: Session, slug: str | None) -> Business | None:
    if not slug:
        return None
    business = db.execute(
        select(Business).where(Business.slug == slug)
    ).scalar_one_or_none()
    if business is None or not business.public_booking_enabled:
        return None
    return business


def _build_tools(
    db: Session,
    business: Business,
    conversation: Conversation | None,
    session: BookingSession | None = None,
) -> list[RawFunctionTool]:
    """Expose the twelve existing tools to the model as LiveKit function tools.

    Every call is dispatched through :func:`app.ai.registry.execute`, so tenant
    isolation, validation and the deterministic booking engine are all preserved
    and nothing is duplicated. Tool calls are recorded against the conversation
    exactly like the web-chat channel does. The shared booking ``session`` is
    attached so the tools remember the service, day and offered slots across
    turns.
    """
    ctx = VoxoraToolContext(
        db=db,
        business=business,
        conversation=conversation,
        source=AppointmentSource.AI_VOICE,
        session=session,
    )

    tools: list[RawFunctionTool] = []
    for schema in registry.schemas():
        function = schema["function"]
        tools.append(
            _make_tool(ctx, function["name"], function["description"], function["parameters"])
        )
    return tools


def _make_tool(
    ctx: VoxoraToolContext, name: str, description: str, parameters: dict[str, Any]
) -> RawFunctionTool:
    async def _call(raw_arguments: dict[str, Any]) -> dict[str, Any]:
        outcome = registry.execute(ctx, name, raw_arguments or {})
        if ctx.conversation is not None:
            conversation_service.record_tool_call(
                ctx.db,
                ctx.conversation,
                tool_name=outcome.name,
                arguments=outcome.arguments,
                result=outcome.result,
                status=outcome.status,
                error=outcome.error,
            )
        return outcome.result

    return function_tool(
        _call,
        raw_schema={"name": name, "description": description, "parameters": parameters},
    )


class VoxoraReceptionist(Agent):
    """The receptionist persona for one session; behaviour lives in the prompt."""

    def __init__(
        self,
        *,
        instructions: str,
        tools: list[RawFunctionTool],
        on_user_message: Any | None = None,
    ) -> None:
        super().__init__(instructions=instructions, tools=tools)
        #: Called with the caller's transcript as soon as a turn is finalised,
        #: before the model answers. It folds the message into the booking state
        #: and returns a short "already known" note to add to this turn.
        self._on_user_message = on_user_message

    async def on_user_turn_completed(self, turn_ctx: Any, new_message: Any) -> None:
        if self._on_user_message is None:
            return
        try:
            text = getattr(new_message, "text_content", None) or ""
            if not text:
                return
            note = self._on_user_message(text)
            if note:
                # Tell the model what is already known this turn, so it answers
                # the latest message instead of repeating an earlier question.
                turn_ctx.add_message(role="system", content=note)
        except Exception:  # noqa: BLE001 - state bookkeeping must never break a call
            logger.exception("booking-state update failed")


async def entrypoint(ctx: JobContext) -> None:
    """Handle one customer session in its own LiveKit room."""
    await ctx.connect()

    slug = slug_from_room(ctx.room.name)
    db = SessionLocal()
    business = _load_business(db, slug)
    if business is None:
        logger.warning("voice job for unknown business %r — ending session", slug)
        db.close()
        await ctx.room.disconnect()
        return

    conversation: Conversation | None = None
    if conversation_service.history_enabled(db, business.id):
        conversation = conversation_service.create_conversation(
            db, business, channel=ConversationChannel.BROWSER_VOICE
        )

    # One booking state for this live call. Keyed by the conversation when we
    # have one, otherwise by a per-session id, so the receptionist remembers the
    # service, day and offered slots between turns instead of re-asking.
    state_key = str(conversation.id) if conversation is not None else uuid.uuid4().hex
    session_state = state_store.ensure(state_key)

    def _note_user_message(text: str) -> str | None:
        if session_state is None:
            return None
        _interpret_user_turn(db, business, session_state, text)
        return build_state_summary(session_state) or None

    tools = _build_tools(db, business, conversation, session_state)
    instructions = build_system_prompt(db, business) + _VOICE_STYLE
    # Bias recognition toward this business's own names and terms.
    vocabulary = build_speech_vocabulary(db, business)

    def _record_message(item: Any) -> None:
        if conversation is None:
            return
        try:
            if getattr(item, "type", None) != "message":
                return
            text = item.text_content
            if not text:
                return
            if item.role == "user":
                conversation_service.add_message(db, conversation, MessageRole.USER, text)
            elif item.role == "assistant":
                conversation_service.add_message(
                    db, conversation, MessageRole.ASSISTANT, text
                )
        except Exception:  # noqa: BLE001 - persistence must never break the call
            logger.exception("failed to persist voice transcript")

    silero_vad = silero.VAD.load()
    stt_plugin = VoxoraSTT(vocabulary=vocabulary)

    def _publish_diagnostics(metrics: dict[str, Any]) -> None:
        """Send this turn's real speech metrics to the browser for its dev panel."""
        payload = json.dumps(metrics).encode("utf-8")

        async def _send() -> None:
            try:
                await ctx.room.local_participant.publish_data(
                    payload, topic=_DIAG_TOPIC
                )
            except Exception:  # noqa: BLE001 - diagnostics must never break a call
                pass

        asyncio.create_task(_send())

    stt_plugin.on_result = _publish_diagnostics

    session = AgentSession(
        vad=silero_vad,
        # Local whisper is batch-only, so wrap it in a VAD-driven stream.
        stt=stt.StreamAdapter(stt=stt_plugin, vad=silero_vad),
        llm=VoxoraLLM(),
        tts=VoxoraTTS(),
        # Everything stays on this machine. End-of-turn is decided by silence,
        # with a short pause so a caller who briefly hesitates ("between ten…
        # and twelve") is not cut off, and a ceiling so no one waits long after
        # they stop. Interruptions are VAD-detected, and a short burst that turns
        # out to be background noise resumes the agent rather than dropping it.
        turn_handling={
            "turn_detection": "vad",
            "endpointing": {"min_delay": 0.6, "max_delay": 2.5},
            "interruption": {
                "mode": "vad",
                "min_duration": 0.5,
                "resume_false_interruption": True,
            },
        },
    )

    @session.on("conversation_item_added")
    def _on_item(event: Any) -> None:
        _record_message(getattr(event, "item", event))

    async def _on_shutdown(_reason: str) -> None:
        if conversation is not None:
            conversation_service.end_conversation(
                db, conversation, conversation_status=ConversationStatus.ENDED
            )
        db.close()

    ctx.add_shutdown_callback(_on_shutdown)

    await session.start(
        agent=VoxoraReceptionist(
            instructions=instructions,
            tools=tools,
            on_user_message=_note_user_message,
        ),
        room=ctx.room,
    )
    await session.generate_reply(instructions=_GREETING_INSTRUCTIONS)


def main() -> None:
    """Worker entry point (``python -m app.voice.livekit_agent dev``)."""
    options = WorkerOptions(entrypoint_fnc=entrypoint)
    if settings.livekit_url:
        options.ws_url = settings.livekit_url
    if settings.livekit_api_key:
        options.api_key = settings.livekit_api_key
    if settings.livekit_api_secret:
        options.api_secret = settings.livekit_api_secret
    cli.run_app(options)


if __name__ == "__main__":
    main()
