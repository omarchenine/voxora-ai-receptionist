"""Telephony schemas: phone-number management and call sessions."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import CallDirection, CallStatus


# --- Phone numbers (tenant-scoped) ---
class PhoneNumberCreate(BaseModel):
    number: str = Field(min_length=3, max_length=32)
    label: str | None = Field(default=None, max_length=100)
    provider: str = Field(default="generic_sip", max_length=32)
    allow_inbound: bool = True
    allow_outbound: bool = False
    active: bool = True


class PhoneNumberUpdate(BaseModel):
    number: str | None = Field(default=None, min_length=3, max_length=32)
    label: str | None = Field(default=None, max_length=100)
    provider: str | None = Field(default=None, max_length=32)
    allow_inbound: bool | None = None
    allow_outbound: bool | None = None
    active: bool | None = None


class PhoneNumberRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    business_id: uuid.UUID
    number: str
    label: str | None
    provider: str
    allow_inbound: bool
    allow_outbound: bool
    active: bool
    created_at: datetime


# --- Call sessions ---
class CallSessionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    business_id: uuid.UUID
    conversation_id: uuid.UUID | None
    direction: CallDirection
    status: CallStatus
    provider: str
    provider_call_id: str | None
    from_number: str | None
    to_number: str | None
    started_at: datetime
    ended_at: datetime | None
    error: str | None


# --- Provider-facing (PBX / gateway) ---
class InboundCallRequest(BaseModel):
    """Webhook body a PBX posts when a call arrives."""

    direction: str = "inbound"
    to: str | None = None
    from_: str | None = Field(default=None, alias="from")
    call_id: str | None = None
    #: Extra provider-specific payload (LiveKit attributes, Asterisk variables…).
    metadata: dict[str, Any] = Field(default_factory=dict)

    model_config = ConfigDict(populate_by_name=True)


class CallSessionStartedResponse(BaseModel):
    call_session_id: uuid.UUID
    business_id: uuid.UUID
    business_name: str
    receptionist_name: str
    greeting: str | None
    direction: CallDirection


class CallTurnResponse(BaseModel):
    transcript: str
    reply: str
    conversation_id: uuid.UUID | None
    escalated: bool
    audio_base64: str | None
    audio_mime: str | None
    tts_error: str | None


class OutboundCallRequest(BaseModel):
    """Originate a call from one of the business's outbound-enabled lines."""

    from_: str = Field(min_length=3, max_length=32, alias="from")
    to: str = Field(min_length=3, max_length=32)

    model_config = ConfigDict(populate_by_name=True)
