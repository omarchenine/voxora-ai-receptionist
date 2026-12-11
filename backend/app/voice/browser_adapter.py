"""WebSocket adapter for the browser voice channel (push-to-talk).

The browser records one utterance, streams the raw audio bytes over the socket,
and receives status updates, the transcript, the agent reply and — when Piper is
installed — spoken audio. Nothing about the channel leaks into the agent: the
socket hands audio to :func:`app.voice.pipeline.run_voice_turn`, which calls the
same engine used by web chat and (later) telephony.
"""

from __future__ import annotations

import base64
import json
import uuid
from typing import Any

from fastapi import WebSocket, WebSocketDisconnect
from sqlalchemy.orm import Session

from app.ai.llm import LLMClient, LLMUnavailableError
from app.models.account import Business
from app.models.conversation import Conversation
from app.models.enums import ConversationChannel, ConversationStatus
from app.services import conversation_service
from app.voice.pipeline import run_voice_turn
from app.voice.stt import SpeechToText, VoiceUnavailableError
from app.voice.tts import TextToSpeech

_UNAVAILABLE_MESSAGE = (
    "The AI receptionist is temporarily unavailable. Please try again in a moment."
)


async def _send(websocket: WebSocket, payload: dict[str, Any]) -> None:
    await websocket.send_text(json.dumps(payload))


async def _handle_audio(
    websocket: WebSocket,
    db: Session,
    business: Business,
    conversation: Conversation | None,
    audio: bytes,
    *,
    llm: LLMClient,
    stt: SpeechToText,
    tts: TextToSpeech,
    turn_id: str,
    session_key: str,
) -> Conversation | None:
    """Process one recorded utterance and stream the results back.

    Every outbound message carries the ``turn_id`` of the customer utterance it
    answers, so the client can discard anything that belongs to a turn it has
    already moved past and can never replay an old reply over a newer one. The
    read of the socket is deliberately serial — the next utterance is not read
    until this turn has been answered — so a customer turn is processed exactly
    once, in order.
    """
    await _send(websocket, {"type": "status", "state": "transcribing", "turn_id": turn_id})
    try:
        await _send(websocket, {"type": "status", "state": "thinking", "turn_id": turn_id})
        result = await run_voice_turn(
            db,
            business,
            audio=audio,
            content_type=None,
            llm=llm,
            stt=stt,
            tts=tts,
            conversation=conversation,
            channel=ConversationChannel.BROWSER_VOICE,
            session_key=session_key,
        )
    except VoiceUnavailableError as exc:
        await _send(
            websocket, {"type": "unavailable", "message": str(exc), "turn_id": turn_id}
        )
        return conversation
    except LLMUnavailableError:
        await _send(
            websocket, {"type": "error", "message": _UNAVAILABLE_MESSAGE, "turn_id": turn_id}
        )
        return conversation

    if result.transcript:
        await _send(
            websocket, {"type": "transcript", "text": result.transcript, "turn_id": turn_id}
        )
    await _send(websocket, {"type": "reply", "text": result.reply, "turn_id": turn_id})

    if result.audio:
        await _send(
            websocket, {"type": "status", "state": "speaking", "turn_id": turn_id}
        )
        await _send(
            websocket,
            {
                "type": "audio",
                "mime": result.audio_mime,
                "data": base64.b64encode(result.audio).decode("ascii"),
                "turn_id": turn_id,
            },
        )
    elif result.tts_error:
        await _send(websocket, {"type": "notice", "message": result.tts_error, "turn_id": turn_id})

    if conversation is None and result.conversation_id is not None:
        conversation = conversation_service.get_conversation(
            db, business.id, result.conversation_id
        )

    await _send(
        websocket,
        {
            "type": "done",
            "conversation_id": str(result.conversation_id)
            if result.conversation_id
            else None,
            "escalated": result.escalated,
            "turn_id": turn_id,
        },
    )
    return conversation


async def serve_browser_voice(
    websocket: WebSocket,
    business: Business,
    *,
    db: Session,
    llm: LLMClient,
    stt: SpeechToText,
    tts: TextToSpeech,
) -> None:
    """Drive a browser voice session until the client disconnects or ends it."""
    await websocket.accept()
    conversation: Conversation | None = None
    # One identity for this live call, so the booking state survives between
    # turns even when the business has conversation history switched off.
    session_key = uuid.uuid4().hex

    try:
        await _send(websocket, {"type": "ready"})

        while True:
            message = await websocket.receive()
            if message["type"] == "websocket.disconnect":
                break

            text = message.get("text")
            if text is not None:
                try:
                    command = json.loads(text)
                except json.JSONDecodeError:
                    continue
                action = command.get("type")
                if action == "start":
                    await _send(websocket, {"type": "ready"})
                elif action == "end":
                    if conversation is not None:
                        conversation_service.end_conversation(
                            db, conversation, conversation_status=ConversationStatus.ENDED
                        )
                    await _send(
                        websocket,
                        {
                            "type": "ended",
                            "conversation_id": str(conversation.id)
                            if conversation
                            else None,
                        },
                    )
                    break
                continue

            audio = message.get("bytes")
            if not audio:
                continue

            conversation = await _handle_audio(
                websocket,
                db,
                business,
                conversation,
                audio,
                llm=llm,
                stt=stt,
                tts=tts,
                turn_id=uuid.uuid4().hex,
                session_key=session_key,
            )
    except WebSocketDisconnect:
        # The customer closed the tab or navigated away — nothing to clean up;
        # raw audio is never stored and transcripts were already committed.
        return
