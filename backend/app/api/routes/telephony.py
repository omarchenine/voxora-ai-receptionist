"""Telephony endpoints.

Two surfaces:

* **Provider-facing** (``/telephony/...``) — called *by the PBX/gateway*, not by
  a browser. Guarded by ``TELEPHONY_ENABLED`` and, when set, a shared secret in
  the ``X-Telephony-Secret`` header. These endpoints resolve the business from
  the dialed number, open a call session, and pass caller audio into the shared
  agent engine through :class:`app.voice.telephony_adapter.TelephonySession`.
* **Tenant-scoped** (``/businesses/current/phone-numbers`` and
  ``/businesses/current/calls``) — owners register numbers and review the call
  log.

Asterisk, LiveKit or any SIP gateway can drive the provider-facing surface; the
appointment engine has no dependency on any of them.
"""

from __future__ import annotations

import base64
import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.llm import LLMClient, LLMUnavailableError
from app.api.routes.agent import get_agent_llm
from app.core.config import settings
from app.core.database import get_db
from app.core.tenant import BusinessContext, get_business_context
from app.models.account import Business
from app.models.enums import CallDirection
from app.models.telephony import CallSession
from app.schemas.telephony import (
    CallSessionRead,
    CallSessionStartedResponse,
    CallTurnResponse,
    InboundCallRequest,
    OutboundCallRequest,
    PhoneNumberCreate,
    PhoneNumberRead,
    PhoneNumberUpdate,
)
from app.services import conversation_service, telephony_service
from app.voice.stt import SpeechToText, VoiceUnavailableError, get_stt
from app.voice.telephony_adapter import (
    TelephonySession,
    TelephonyUnavailableError,
    get_telephony_adapter,
    telephony_available,
)
from app.voice.tts import TextToSpeech, get_tts

router = APIRouter()
#: Tenant-scoped management surface (phone numbers + call log). Mounted under
#: ``/businesses/current/telephony`` so it shares the ``X-Business-Id`` contract
#: with every other owner-facing endpoint.
tenant_router = APIRouter()

_UNAVAILABLE_MESSAGE = (
    "The AI receptionist is temporarily unavailable. Please try again in a moment."
)


# --------------------------------------------------------------------------- #
# Provider-facing guard
# --------------------------------------------------------------------------- #
def require_telephony(
    x_telephony_secret: str | None = Header(default=None, alias="X-Telephony-Secret"),
) -> None:
    """Reject provider calls unless the channel is enabled and authenticated."""
    ready, reason = telephony_available()
    if not ready:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=reason or "The telephone channel is unavailable.",
        )
    if settings.telephony_shared_secret and x_telephony_secret != settings.telephony_shared_secret:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid telephony secret.",
        )


def _load_session(db: Session, call_session_id: uuid.UUID):
    """Load a call session by id.

    Looked up directly rather than through the tenant-scoped helper because the
    provider calling this endpoint is not a member of any business.
    """
    record = db.execute(
        select(CallSession).where(CallSession.id == call_session_id)
    ).scalar_one_or_none()
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Call session not found"
        )
    business = db.get(Business, record.business_id)
    if business is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Call session not found"
        )
    return record, business


@router.get("/status")
def telephony_status() -> dict:
    """Report the telephone channel's readiness (no secrets are returned)."""
    ready, reason = telephony_available()
    return {
        "enabled": settings.telephony_enabled,
        "provider": settings.telephony_provider,
        "ready": ready,
        "reason": reason,
        "shared_secret_required": bool(settings.telephony_shared_secret),
    }


@router.post(
    "/inbound",
    response_model=CallSessionStartedResponse,
    dependencies=[Depends(require_telephony)],
)
def inbound_call(data: InboundCallRequest, db: Session = Depends(get_db)) -> CallSessionStartedResponse:
    """A PBX posts here when a call arrives; the dialed number resolves the tenant."""
    try:
        adapter = get_telephony_adapter()
    except TelephonyUnavailableError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc

    payload = {"direction": data.direction, "to": data.to, "from": data.from_, "call_id": data.call_id, **data.metadata}
    event = adapter.parse_event(payload)

    if not event.to_number:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The call event must include the dialed number ('to').",
        )

    phone_number = telephony_service.resolve_by_number(db, event.to_number)
    if phone_number is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No business is routed to that number.",
        )

    business = db.get(Business, phone_number.business_id)
    if business is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="No business is routed to that number."
        )

    # Idempotent: a re-delivered webhook maps to the same call session.
    existing = None
    if event.provider_call_id:
        existing = telephony_service.find_by_provider_call_id(
            db, event.provider, event.provider_call_id
        )
    session = existing or telephony_service.create_call_session(
        db,
        business,
        direction=event.direction,
        provider=event.provider,
        provider_call_id=event.provider_call_id,
        from_number=event.from_number,
        to_number=event.to_number,
        phone_number=phone_number,
    )

    settings_row = business.settings
    return CallSessionStartedResponse(
        call_session_id=session.id,
        business_id=business.id,
        business_name=business.name,
        receptionist_name=settings_row.receptionist_name if settings_row else "Ava",
        greeting=settings_row.greeting if settings_row else None,
        direction=session.direction,
    )


@router.post(
    "/calls/{call_session_id}/audio",
    response_model=CallTurnResponse,
    dependencies=[Depends(require_telephony)],
)
async def call_audio(
    call_session_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    llm: LLMClient = Depends(get_agent_llm),
    stt: SpeechToText = Depends(get_stt),
    tts: TextToSpeech = Depends(get_tts),
) -> CallTurnResponse:
    """One recorded utterance from the caller: raw audio body → transcript + reply + audio."""
    session, business = _load_session(db, call_session_id)
    audio = await request.body()
    if not audio:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Empty audio body."
        )

    conversation = (
        conversation_service.get_conversation(db, business.id, session.conversation_id)
        if session.conversation_id
        else None
    )
    driver = TelephonySession(
        db,
        business=business,
        call=session,
        llm=llm,
        stt=stt,
        tts=tts,
        conversation=conversation,
    )
    try:
        turn = await driver.handle_audio(audio, content_type=request.headers.get("content-type"))
    except VoiceUnavailableError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except LLMUnavailableError:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=_UNAVAILABLE_MESSAGE) from None

    return CallTurnResponse(
        transcript=turn.transcript,
        reply=turn.reply,
        conversation_id=turn.conversation_id,
        escalated=turn.escalated,
        audio_base64=base64.b64encode(turn.audio).decode("ascii") if turn.audio else None,
        audio_mime=turn.audio_mime,
        tts_error=turn.tts_error,
    )


@router.post(
    "/calls/{call_session_id}/hangup",
    response_model=CallSessionRead,
    dependencies=[Depends(require_telephony)],
)
def hangup(call_session_id: uuid.UUID, db: Session = Depends(get_db)) -> CallSessionRead:
    """Called when the caller hangs up: end the call and its conversation."""
    session, business = _load_session(db, call_session_id)
    conversation = (
        conversation_service.get_conversation(db, business.id, session.conversation_id)
        if session.conversation_id
        else None
    )
    driver = TelephonySession(
        db,
        business=business,
        call=session,
        llm=None,  # type: ignore[arg-type]  # not used by hangup()
        stt=None,  # type: ignore[arg-type]
        tts=None,  # type: ignore[arg-type]
        conversation=conversation,
    )
    ended = driver.hangup()
    return CallSessionRead.model_validate(ended)


@router.get(
    "/calls/{call_session_id}",
    response_model=CallSessionRead,
    dependencies=[Depends(require_telephony)],
)
def get_call(call_session_id: uuid.UUID, db: Session = Depends(get_db)) -> CallSessionRead:
    session, _business = _load_session(db, call_session_id)
    return CallSessionRead.model_validate(session)


@router.post(
    "/outbound",
    response_model=CallSessionStartedResponse,
    dependencies=[Depends(require_telephony)],
)
def outbound_call(data: OutboundCallRequest, db: Session = Depends(get_db)) -> CallSessionStartedResponse:
    """Place an outbound call through the configured provider.

    Requires the provider to support outbound dialing (e.g. a LiveKit SIP trunk
    or an Asterisk ``originate`` bridge). Without that, this returns 501 rather
    than pretending a call was placed.
    """
    adapter = get_telephony_adapter()
    from_number = telephony_service.normalize_number(data.from_)
    to_number = telephony_service.normalize_number(data.to)
    # Resolve the tenant from the business line the call is placed from.
    record = telephony_service.resolve_by_number(db, from_number)
    if record is None or not record.allow_outbound or not to_number:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No outbound-enabled number is routed for that line.",
        )
    business = db.get(Business, record.business_id)
    if business is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found.")
    try:
        provider_call_id = adapter.dial(to_number=to_number, business=business)
    except TelephonyUnavailableError as exc:
        raise HTTPException(status_code=status.HTTP_501_NOT_IMPLEMENTED, detail=str(exc)) from exc

    session = telephony_service.create_call_session(
        db,
        business,
        direction=CallDirection.OUTBOUND,
        provider=adapter.provider,
        provider_call_id=provider_call_id,
        from_number=record.number,
        to_number=to_number,
        phone_number=record,
    )
    settings_row = business.settings
    return CallSessionStartedResponse(
        call_session_id=session.id,
        business_id=business.id,
        business_name=business.name,
        receptionist_name=settings_row.receptionist_name if settings_row else "Ava",
        greeting=settings_row.greeting if settings_row else None,
        direction=session.direction,
    )


# --------------------------------------------------------------------------- #
# Tenant-scoped management
# --------------------------------------------------------------------------- #
@tenant_router.get("/phone-numbers", response_model=list[PhoneNumberRead])
def list_numbers(
    context: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> list[PhoneNumberRead]:
    records = telephony_service.list_phone_numbers(db, context.business_id)
    return [PhoneNumberRead.model_validate(record) for record in records]


@tenant_router.post("/phone-numbers", response_model=PhoneNumberRead, status_code=status.HTTP_201_CREATED)
def create_number(
    data: PhoneNumberCreate,
    context: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> PhoneNumberRead:
    record = telephony_service.create_phone_number(db, context.business, context.user, data=data)
    return PhoneNumberRead.model_validate(record)


@tenant_router.patch("/phone-numbers/{phone_number_id}", response_model=PhoneNumberRead)
def update_number(
    phone_number_id: uuid.UUID,
    data: PhoneNumberUpdate,
    context: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> PhoneNumberRead:
    record = telephony_service.update_phone_number(
        db, context.business, context.user, phone_number_id, data=data
    )
    return PhoneNumberRead.model_validate(record)


@tenant_router.delete("/phone-numbers/{phone_number_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_number(
    phone_number_id: uuid.UUID,
    context: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
):
    telephony_service.delete_phone_number(db, context.business, context.user, phone_number_id)


@tenant_router.get("/calls", response_model=list[CallSessionRead])
def list_calls(
    context: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> list[CallSessionRead]:
    records = telephony_service.list_call_sessions(db, context.business_id)
    return [CallSessionRead.model_validate(record) for record in records]
