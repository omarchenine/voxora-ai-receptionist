"""Telephony persistence: number → business routing and call sessions.

Deliberately thin. This module knows nothing about Asterisk or LiveKit; it only
records which number belongs to which business and the lifecycle of a call. The
call's audio is handled by :mod:`app.voice.telephony_adapter`, which feeds the
shared agent engine.
"""

from __future__ import annotations

import re
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.account import Business, User
from app.models.enums import CallDirection, CallStatus
from app.models.telephony import CallSession, PhoneNumber
from app.services.audit_service import record_audit

_NON_DIALABLE = re.compile(r"[^\d+]")


def normalize_number(number: str | None) -> str:
    """Best-effort canonical form: keep digits and a leading ``+``.

    ``"+1 (415) 555-0123"`` → ``"+14155550123"``; a SIP extension ``"2001"``
    stays ``"2001"``.
    """
    if not number:
        return ""
    cleaned = _NON_DIALABLE.sub("", number.strip())
    # A lone "+" (or "" after stripping) is not a usable number.
    return cleaned if cleaned not in {"", "+"} else ""


def _not_found() -> Exception:
    from fastapi import HTTPException, status

    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND, detail="Phone number not found"
    )


# --------------------------------------------------------------------------- #
# Phone numbers
# --------------------------------------------------------------------------- #
def list_phone_numbers(db: Session, business_id: uuid.UUID) -> list[PhoneNumber]:
    return list(
        db.execute(
            select(PhoneNumber)
            .where(PhoneNumber.business_id == business_id)
            .order_by(PhoneNumber.number)
        ).scalars()
    )


def get_phone_number(
    db: Session, business_id: uuid.UUID, phone_number_id: uuid.UUID
) -> PhoneNumber:
    record = db.execute(
        select(PhoneNumber).where(
            PhoneNumber.id == phone_number_id,
            PhoneNumber.business_id == business_id,
        )
    ).scalar_one_or_none()
    if record is None:
        raise _not_found()
    return record


def resolve_by_number(db: Session, number: str) -> PhoneNumber | None:
    """Find the active phone number record for a dialed number."""
    canonical = normalize_number(number)
    if not canonical:
        return None
    record = db.execute(
        select(PhoneNumber).where(PhoneNumber.number == canonical)
    ).scalar_one_or_none()
    if record is None or not record.active:
        return None
    return record


def create_phone_number(
    db: Session, business: Business, actor: User | None, *, data
) -> PhoneNumber:
    from fastapi import HTTPException, status

    canonical = normalize_number(data.number)
    if not canonical:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Enter a valid phone number or SIP extension.",
        )
    existing = db.execute(
        select(PhoneNumber).where(PhoneNumber.number == canonical)
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="That number is already routed to a business.",
        )
    record = PhoneNumber(
        business_id=business.id,
        number=canonical,
        label=data.label,
        provider=data.provider,
        allow_inbound=data.allow_inbound,
        allow_outbound=data.allow_outbound,
        active=data.active,
    )
    db.add(record)
    db.flush()
    record_audit(
        db,
        action="phone_number.created",
        business_id=business.id,
        actor_user_id=actor.id if actor else None,
        entity_type="phone_number",
        entity_id=record.id,
        details={"number": canonical},
    )
    db.commit()
    db.refresh(record)
    return record


def update_phone_number(
    db: Session, business: Business, actor: User | None, phone_number_id: uuid.UUID, *, data
) -> PhoneNumber:
    from fastapi import HTTPException, status

    record = get_phone_number(db, business.id, phone_number_id)
    payload = data.model_dump(exclude_unset=True)
    if "number" in payload and payload["number"] is not None:
        canonical = normalize_number(payload["number"])
        if not canonical:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Enter a valid phone number or SIP extension.",
            )
        clash = db.execute(
            select(PhoneNumber).where(
                PhoneNumber.number == canonical, PhoneNumber.id != record.id
            )
        ).scalar_one_or_none()
        if clash is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="That number is already routed to a business.",
            )
        payload["number"] = canonical
    for field, value in payload.items():
        setattr(record, field, value)
    record_audit(
        db,
        action="phone_number.updated",
        business_id=business.id,
        actor_user_id=actor.id if actor else None,
        entity_type="phone_number",
        entity_id=record.id,
        details={"fields": sorted(payload.keys())},
    )
    db.commit()
    db.refresh(record)
    return record


def delete_phone_number(
    db: Session, business: Business, actor: User | None, phone_number_id: uuid.UUID
) -> None:
    record = get_phone_number(db, business.id, phone_number_id)
    db.delete(record)
    record_audit(
        db,
        action="phone_number.deleted",
        business_id=business.id,
        actor_user_id=actor.id if actor else None,
        entity_type="phone_number",
        entity_id=phone_number_id,
    )
    db.commit()


# --------------------------------------------------------------------------- #
# Call sessions
# --------------------------------------------------------------------------- #
def create_call_session(
    db: Session,
    business: Business,
    *,
    direction: CallDirection,
    provider: str,
    provider_call_id: str | None = None,
    from_number: str | None = None,
    to_number: str | None = None,
    phone_number: PhoneNumber | None = None,
    status: CallStatus = CallStatus.RINGING,
) -> CallSession:
    session = CallSession(
        business_id=business.id,
        phone_number_id=phone_number.id if phone_number else None,
        direction=direction,
        status=status,
        provider=provider,
        provider_call_id=provider_call_id,
        from_number=normalize_number(from_number) or from_number,
        to_number=normalize_number(to_number) or to_number,
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return session


def get_call_session(
    db: Session, business_id: uuid.UUID, call_session_id: uuid.UUID
) -> CallSession | None:
    return db.execute(
        select(CallSession).where(
            CallSession.id == call_session_id,
            CallSession.business_id == business_id,
        )
    ).scalar_one_or_none()


def find_by_provider_call_id(
    db: Session, provider: str, provider_call_id: str
) -> CallSession | None:
    """Idempotency helper: re-delivered webhooks map to the same session."""
    return db.execute(
        select(CallSession).where(
            CallSession.provider == provider,
            CallSession.provider_call_id == provider_call_id,
        )
    ).scalar_one_or_none()


def set_conversation(
    db: Session, session: CallSession, conversation_id: uuid.UUID
) -> CallSession:
    session.conversation_id = conversation_id
    db.commit()
    db.refresh(session)
    return session


def mark_active(db: Session, session: CallSession) -> CallSession:
    if session.status == CallStatus.RINGING:
        session.status = CallStatus.ACTIVE
        db.commit()
        db.refresh(session)
    return session


def end_call(
    db: Session,
    session: CallSession,
    *,
    status: CallStatus = CallStatus.ENDED,
    error: str | None = None,
) -> CallSession:
    if session.ended_at is None:
        session.status = status
        session.ended_at = func.now()
        if error:
            session.error = error
        db.commit()
        db.refresh(session)
    return session


def list_call_sessions(
    db: Session, business_id: uuid.UUID, *, limit: int = 50
) -> list[CallSession]:
    return list(
        db.execute(
            select(CallSession)
            .where(CallSession.business_id == business_id)
            .order_by(CallSession.started_at.desc())
            .limit(limit)
        ).scalars()
    )
