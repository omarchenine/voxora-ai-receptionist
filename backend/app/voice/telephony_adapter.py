"""Telephony adapter interface and provider implementations.

A *separate* adapter layer sits between a PBX/gateway and the shared agent
engine, exactly as the browser adapter does for the microphone. The appointment
engine never depends on Asterisk or LiveKit: the adapter only translates
provider call events into a :class:`CallEvent`, and then hands raw audio to
:func:`app.voice.pipeline.run_voice_turn` — the same pipeline browser voice uses.

Two providers ship here:

* ``generic_sip`` — a provider-agnostic webhook contract. Asterisk (via ARI/AGI
  or a dialplan ``CURL``/``AGI`` script), FreeSWITCH or any SIP gateway can post
  call events and audio to the VOXORA telephony endpoints.
* ``livekit`` — LiveKit SIP / Agents. The LiveKit SDK is an *optional*
  dependency; without it the adapter reports itself unavailable rather than
  pretending to work.
"""

from __future__ import annotations

import importlib.util
import uuid
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

from sqlalchemy.orm import Session

from app.ai.llm import LLMClient
from app.core.config import settings
from app.models.account import Business
from app.models.conversation import Conversation
from app.models.enums import CallDirection, ConversationChannel
from app.models.telephony import CallSession
from app.services import conversation_service, telephony_service
from app.voice.pipeline import VoiceTurnResult, run_voice_turn
from app.voice.stt import SpeechToText
from app.voice.tts import TextToSpeech


class TelephonyUnavailableError(RuntimeError):
    """Raised when the configured provider cannot be used on this machine."""


# --------------------------------------------------------------------------- #
# Provider-neutral call event
# --------------------------------------------------------------------------- #
@dataclass(slots=True)
class CallEvent:
    """What an inbound (or outbound) call looks like to VOXORA.

    ``to_number`` is the number the customer dialed; it is what maps the call to
    a business (tenant resolution). ``provider_call_id`` identifies the call at
    the provider and makes webhook re-delivery idempotent.
    """

    direction: CallDirection
    to_number: str | None
    from_number: str | None
    provider_call_id: str | None
    provider: str
    raw: dict[str, Any] = field(default_factory=dict)


@runtime_checkable
class TelephonyAdapter(Protocol):
    """Interface every telephony provider implements."""

    provider: str

    def available(self) -> tuple[bool, str | None]:
        """Return ``(ready, reason)`` describing whether calls can flow."""

    def parse_event(self, payload: dict[str, Any]) -> CallEvent:
        """Translate a provider webhook body into a :class:`CallEvent`."""

    def dial(self, *, to_number: str, business: Business) -> str:
        """Place an outbound call; return the provider call id.

        Raises :class:`TelephonyUnavailableError` when outbound dialing is not
        configured — VOXORA does not pretend to place calls it cannot place.
        """


class GenericSipAdapter:
    """Provider-agnostic adapter: whatever the PBX posts is the truth.

    Webhook body (JSON)::

        {
          "direction": "inbound",         # optional, defaults to inbound
          "from": "+14155550000",
          "to": "+14155551234",           # the dialed number
          "call_id": "asterisk-uniqueid"  # provider's own id
        }
    """

    provider = "generic_sip"

    def available(self) -> tuple[bool, str | None]:
        if not settings.telephony_enabled:
            return False, (
                "The telephone channel is disabled. Set TELEPHONY_ENABLED=true "
                "and register a phone number before routing calls."
            )
        return True, None

    def parse_event(self, payload: dict[str, Any]) -> CallEvent:
        direction_raw = str(payload.get("direction") or "inbound").lower()
        direction = (
            CallDirection.OUTBOUND
            if direction_raw == CallDirection.OUTBOUND.value
            else CallDirection.INBOUND
        )
        return CallEvent(
            direction=direction,
            to_number=payload.get("to") or payload.get("to_number"),
            from_number=payload.get("from") or payload.get("from_number"),
            provider_call_id=payload.get("call_id") or payload.get("provider_call_id"),
            provider=self.provider,
            raw=payload,
        )

    def dial(self, *, to_number: str, business: Business) -> str:  # noqa: ARG002
        raise TelephonyUnavailableError(
            "Outbound dialing is not configured for the generic SIP adapter. "
            "Originate the call from your PBX (Asterisk) and post the call event "
            "to /api/v1/telephony/inbound."
        )


class LiveKitAdapter:
    """LiveKit SIP / Agents adapter (requires the optional ``livekit`` SDK).

    LiveKit delivers calls as rooms and can originate SIP calls through its SIP
    service. Without credentials or the SDK this adapter reports itself
    unavailable instead of faking connectivity.
    """

    provider = "livekit"

    def available(self) -> tuple[bool, str | None]:
        if not settings.telephony_enabled:
            return False, (
                "The telephone channel is disabled. Set TELEPHONY_ENABLED=true "
                "before routing LiveKit calls."
            )
        if importlib.util.find_spec("livekit") is None:
            return False, (
                "The LiveKit SDK is not installed. Run "
                "`uv pip install --python .venv/bin/python livekit livekit-api` "
                "to enable the LiveKit adapter."
            )
        if not (settings.livekit_url and settings.livekit_api_key and settings.livekit_api_secret):
            return False, "LiveKit is not configured (LIVEKIT_URL / LIVEKIT_API_KEY / LIVEKIT_API_SECRET)."
        return True, None

    def parse_event(self, payload: dict[str, Any]) -> CallEvent:
        # LiveKit SIP inbound-call webhooks carry the SIP participant attributes.
        participant = payload.get("participant") or {}
        attributes = payload.get("attributes") or participant.get("attributes") or {}
        to_number = (
            attributes.get("sip.trunkPhoneNumber")
            or attributes.get("sip.phoneNumber")
            or payload.get("to")
        )
        from_number = (
            attributes.get("sip.fromNumber")
            or payload.get("from")
            or payload.get("caller")
        )
        provider_call_id = (
            payload.get("room") or payload.get("room_name") or payload.get("call_id")
        )
        return CallEvent(
            direction=CallDirection.INBOUND,
            to_number=to_number,
            from_number=from_number,
            provider_call_id=provider_call_id,
            provider=self.provider,
            raw=payload,
        )

    def dial(self, *, to_number: str, business: Business) -> str:  # noqa: ARG002
        ready, reason = self.available()
        if not ready:
            raise TelephonyUnavailableError(reason or "LiveKit is unavailable.")
        # The LiveKit SIP API call is synchronous HTTP under the hood.
        try:
            from livekit import api  # type: ignore
        except ImportError as exc:  # pragma: no cover - guarded by available()
            raise TelephonyUnavailableError(
                "The LiveKit SDK is not installed."
            ) from exc

        client = api.LiveKitAPI(settings.livekit_url, settings.livekit_api_key, settings.livekit_api_secret)
        try:
            participant = client.sip.create_sip_participant(
                api.CreateSIPParticipantRequest(
                    sip_trunk_id="",  # configured on the LiveKit side
                    sip_call_to=to_number,
                    room_name=f"outbound-{uuid.uuid4().hex[:8]}",
                )
            )
        finally:
            client.aclose()
        return getattr(participant, "participant_id", None) or f"livekit-{uuid.uuid4().hex[:8]}"


_ADAPTERS: dict[str, type] = {
    GenericSipAdapter.provider: GenericSipAdapter,
    LiveKitAdapter.provider: LiveKitAdapter,
}


def get_telephony_adapter(provider: str | None = None) -> TelephonyAdapter:
    """Return the configured adapter, defaulting to the settings provider."""
    name = (provider or settings.telephony_provider or "generic_sip").lower()
    adapter_cls = _ADAPTERS.get(name)
    if adapter_cls is None:
        raise TelephonyUnavailableError(
            f"Unknown telephony provider '{name}'. Supported: {', '.join(_ADAPTERS)}."
        )
    return adapter_cls()


def telephony_available() -> tuple[bool, str | None]:
    """Report whether the configured telephony adapter can serve calls."""
    try:
        return get_telephony_adapter().available()
    except TelephonyUnavailableError as exc:
        return False, str(exc)


# --------------------------------------------------------------------------- #
# Call session driver — audio ⇄ shared agent engine
# --------------------------------------------------------------------------- #
@dataclass(slots=True)
class TelephonyTurnResult:
    """Result of one spoken turn on a phone call."""

    transcript: str
    reply: str
    conversation_id: uuid.UUID | None
    escalated: bool
    audio: bytes | None
    audio_mime: str | None
    tts_error: str | None


class TelephonySession:
    """Drives one call: audio in → shared agent → audio out.

    This is the only place telephone audio meets the agent, and it reuses
    :func:`run_voice_turn` unchanged, so a phone booking is produced by the same
    deterministic engine as a browser-voice or web-chat booking.
    """

    def __init__(
        self,
        db: Session,
        *,
        business: Business,
        call: CallSession,
        llm: LLMClient,
        stt: SpeechToText,
        tts: TextToSpeech,
        conversation: Conversation | None = None,
    ) -> None:
        self.db = db
        self.business = business
        self.call = call
        self.llm = llm
        self.stt = stt
        self.tts = tts
        self.conversation = conversation

    async def handle_audio(
        self, audio: bytes, *, content_type: str | None = None
    ) -> TelephonyTurnResult:
        """Run one utterance through the shared pipeline (``PHONE`` channel)."""
        telephony_service.mark_active(self.db, self.call)

        result: VoiceTurnResult = await run_voice_turn(
            self.db,
            self.business,
            audio=audio,
            content_type=content_type,
            llm=self.llm,
            stt=self.stt,
            tts=self.tts,
            conversation=self.conversation,
            channel=ConversationChannel.PHONE,
        )

        if self.conversation is None and result.conversation_id is not None:
            self.conversation = conversation_service.get_conversation(
                self.db, self.business.id, result.conversation_id
            )
            if self.conversation is not None:
                telephony_service.set_conversation(
                    self.db, self.call, self.conversation.id
                )

        return TelephonyTurnResult(
            transcript=result.transcript,
            reply=result.reply,
            conversation_id=result.conversation_id,
            escalated=result.escalated,
            audio=result.audio,
            audio_mime=result.audio_mime,
            tts_error=result.tts_error,
        )

    def hangup(self) -> CallSession:
        """End the call and (if it was recorded) its conversation."""
        if self.conversation is not None:
            conversation_service.end_conversation(self.db, self.conversation)
        return telephony_service.end_call(self.db, self.call)


__all__ = [
    "CallEvent",
    "GenericSipAdapter",
    "LiveKitAdapter",
    "TelephonyAdapter",
    "TelephonySession",
    "TelephonyTurnResult",
    "TelephonyUnavailableError",
    "get_telephony_adapter",
    "telephony_available",
]
