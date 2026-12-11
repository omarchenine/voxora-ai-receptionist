"""Public browser voice endpoints: capability status, WebSocket push-to-talk and
LiveKit token minting.

These are unauthenticated, resolved by business slug, and only served when the
business has published its booking page — exactly like the rest of ``/public``.
"""

from __future__ import annotations

import json
import uuid
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, WebSocket, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.llm import LLMClient
from app.api.routes.agent import get_agent_llm
from app.core.config import settings
from app.core.database import get_db
from app.models.account import Business
from app.voice.browser_adapter import serve_browser_voice
from app.voice.rooms import make_room_name
from app.voice.stt import SpeechToText, faster_whisper_available, get_stt
from app.voice.tts import TextToSpeech, get_tts, piper_available

router = APIRouter()

# Custom WebSocket close code: the booking page is not public.
_WS_BUSINESS_UNAVAILABLE = 4404


def _public_business(slug: str, db: Session) -> Business | None:
    business = db.execute(
        select(Business).where(Business.slug == slug)
    ).scalar_one_or_none()
    if business is None or not business.public_booking_enabled:
        return None
    return business


@router.get("/businesses/{slug}/voice/status")
def voice_status(slug: str, db: Session = Depends(get_db)) -> dict:
    """Report whether the local voice models are installed on this machine."""
    if _public_business(slug, db) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="This booking page is not available.",
        )
    stt_ready = faster_whisper_available()
    tts_ready = piper_available()
    return {
        "speech_to_text": stt_ready,
        "text_to_speech": tts_ready,
        # Speech-to-text is required for a voice conversation to work at all;
        # without Piper the reply is still shown as text.
        "voice_ready": stt_ready,
        # The real-time (LiveKit) channel is offered when the server is configured
        # *and* the local speech models are installed.
        "realtime_voice": settings.realtime_voice_ready and stt_ready,
    }


@router.post("/businesses/{slug}/voice/token")
def voice_token(slug: str, db: Session = Depends(get_db)) -> dict:
    """Mint a short-lived LiveKit join token for one customer session.

    The room is bound to this business through its name, so the worker can only
    ever load this tenant's configuration and data.
    """
    business = _public_business(slug, db)
    if business is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="This booking page is not available.",
        )
    if not settings.realtime_voice_ready:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Real-time voice is not enabled on this server.",
        )

    from livekit import api as lk_api

    room = make_room_name(slug)
    token = (
        lk_api.AccessToken(settings.livekit_api_key, settings.livekit_api_secret)
        .with_identity(f"caller-{uuid.uuid4().hex[:8]}")
        .with_name("Customer")
        .with_grants(
            lk_api.VideoGrants(
                room_join=True,
                room=room,
                can_publish=True,
                can_subscribe=True,
                can_publish_data=True,
            )
        )
        .with_metadata(json.dumps({"slug": business.slug, "business_id": str(business.id)}))
        .with_ttl(timedelta(seconds=settings.livekit_room_ttl_seconds))
        .to_jwt()
    )
    return {"url": settings.livekit_url, "room": room, "token": token}


@router.websocket("/businesses/{slug}/voice")
async def browser_voice(
    websocket: WebSocket,
    slug: str,
    db: Session = Depends(get_db),
    llm: LLMClient = Depends(get_agent_llm),
    stt: SpeechToText = Depends(get_stt),
    tts: TextToSpeech = Depends(get_tts),
) -> None:
    business = _public_business(slug, db)
    if business is None:
        await websocket.close(code=_WS_BUSINESS_UNAVAILABLE)
        return
    await serve_browser_voice(websocket, business, db=db, llm=llm, stt=stt, tts=tts)
