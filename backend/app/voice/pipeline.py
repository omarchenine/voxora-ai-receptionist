"""Channel-independent voice turn pipeline: audio → text → agent → audio.

Both the browser adapter (this phase) and the telephony adapter (Phase 6) call
:func:`run_voice_turn`. The agent step is the *same* :func:`app.ai.agent.run_turn`
used by web chat, so every channel books through the identical deterministic
engine.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.ai.agent import run_turn
from app.ai.context import build_speech_vocabulary
from app.ai.llm import LLMClient
from app.models.account import Business
from app.models.conversation import Conversation
from app.models.enums import ConversationChannel
from app.voice.stt import SpeechToText, VoiceUnavailableError
from app.voice.tts import WAV_MIME, TextToSpeech

_EMPTY_TRANSCRIPT_REPLY = "Sorry, I didn't quite catch that. Could you say it again?"


@dataclass
class VoiceTurnResult:
    """Outcome of one spoken turn."""

    transcript: str
    reply: str
    conversation_id: uuid.UUID | None
    escalated: bool
    audio: bytes | None = None
    audio_mime: str | None = None
    #: Set when speech synthesis was unavailable; the caller still has ``reply``.
    tts_error: str | None = None


async def run_voice_turn(
    db: Session,
    business: Business,
    *,
    audio: bytes,
    content_type: str | None,
    llm: LLMClient,
    stt: SpeechToText,
    tts: TextToSpeech,
    conversation: Conversation | None = None,
    channel: ConversationChannel = ConversationChannel.BROWSER_VOICE,
    session_key: str | None = None,
) -> VoiceTurnResult:
    """Transcribe ``audio``, run the agent, and synthesise the reply.

    Raises :class:`VoiceUnavailableError` if speech-to-text is unavailable and
    :class:`app.ai.llm.LLMUnavailableError` if the model cannot be reached.

    ``session_key`` identifies the live call so the booking state survives from
    one spoken turn to the next even when the business does not persist history.
    """
    transcript = stt.transcribe(
        audio,
        content_type=content_type,
        # Bias recognition toward this business's own names and terms.
        initial_prompt=build_speech_vocabulary(db, business),
    )

    if not transcript:
        return VoiceTurnResult(
            transcript="",
            reply=_EMPTY_TRANSCRIPT_REPLY,
            conversation_id=conversation.id if conversation else None,
            escalated=False,
        )

    turn = await run_turn(
        db,
        business,
        user_text=transcript,
        llm=llm,
        conversation=conversation,
        channel=channel,
        session_key=session_key,
    )

    audio_out: bytes | None = None
    tts_error: str | None = None
    try:
        audio_out = tts.synthesize(turn.reply)
    except VoiceUnavailableError as exc:
        tts_error = str(exc)

    return VoiceTurnResult(
        transcript=transcript,
        reply=turn.reply,
        conversation_id=turn.conversation_id,
        escalated=turn.escalated,
        audio=audio_out or None,
        audio_mime=WAV_MIME if audio_out else None,
        tts_error=tts_error,
    )
