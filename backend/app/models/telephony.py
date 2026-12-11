"""Telephony models: phone numbers mapped to businesses and call sessions.

The appointment engine never depends on these tables (or on Asterisk/LiveKit).
They only record where a call came in and which conversation it produced; the
booking itself always flows through the shared booking engine.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    Index,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.models.enums import CallDirection, CallStatus


class PhoneNumber(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A dialable number (e.g. a local SIP extension or a DID) routed to a business."""

    __tablename__ = "phone_numbers"

    business_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    #: E.164 (``+14155550123``) or a local SIP extension (``2001``).
    number: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    label: Mapped[str | None] = mapped_column(String(100), nullable=True)
    provider: Mapped[str] = mapped_column(String(32), default="generic_sip", nullable=False)
    allow_inbound: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    allow_outbound: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    business: Mapped["Business"] = relationship()  # noqa: F821


class CallSession(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One telephone call, inbound or outbound, tied to a business."""

    __tablename__ = "call_sessions"
    __table_args__ = (
        Index("ix_call_sessions_business_started", "business_id", "started_at"),
    )

    business_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    phone_number_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("phone_numbers.id", ondelete="SET NULL"), nullable=True, index=True
    )
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("conversations.id", ondelete="SET NULL"), nullable=True, index=True
    )
    direction: Mapped[CallDirection] = mapped_column(
        SAEnum(CallDirection, native_enum=False, length=16),
        default=CallDirection.INBOUND,
        nullable=False,
    )
    status: Mapped[CallStatus] = mapped_column(
        SAEnum(CallStatus, native_enum=False, length=16),
        default=CallStatus.RINGING,
        nullable=False,
    )
    provider: Mapped[str] = mapped_column(String(32), default="generic_sip", nullable=False)
    #: The PBX/gateway's own identifier for the call (Asterisk uniqueid, LiveKit
    #: room name …). Unique per provider so re-delivered webhooks are idempotent.
    provider_call_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    from_number: Mapped[str | None] = mapped_column(String(32), nullable=True)
    to_number: Mapped[str | None] = mapped_column(String(32), nullable=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
