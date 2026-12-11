"""Telephone channel scenarios.

No PBX is required to prove the architecture: the tests act as a SIP gateway,
posting call events and caller audio to the provider-facing telephony endpoints.
That is exactly the contract Asterisk or LiveKit would use.

The point being verified is that a *phone* call books through the same shared
agent engine as browser voice — a real appointment, tagged with the phone
channel, written by the deterministic booking engine.
"""

from __future__ import annotations

import base64

import pytest

from app.core.config import settings
from app.main import app
from app.voice.stt import get_stt
from app.voice.tts import get_tts
from app.voice.telephony_adapter import LiveKitAdapter, get_telephony_adapter
from tests.test_agent import (
    ScriptedLLM,
    _next_open_day,
    _slots,
    _suite,
    _use_llm,
    say,
    tool,
)
from tests.test_voice import FakeSTT, FakeTTS

TENANT = "/api/v1/businesses/current"
TELEPHONY = "/api/v1/telephony"
VOICE = "/api/v1/public/businesses"


@pytest.fixture
def telephony_enabled():
    """Enable the telephone channel for a test, restoring settings afterwards."""
    previous = (
        settings.telephony_enabled,
        settings.telephony_provider,
        settings.telephony_shared_secret,
    )
    settings.telephony_enabled = True
    settings.telephony_provider = "generic_sip"
    settings.telephony_shared_secret = None
    try:
        yield settings
    finally:
        (
            settings.telephony_enabled,
            settings.telephony_provider,
            settings.telephony_shared_secret,
        ) = previous


def _use_voice(stt: FakeSTT, tts: FakeTTS) -> None:
    app.dependency_overrides[get_stt] = lambda: stt
    app.dependency_overrides[get_tts] = lambda: tts


def _register_number(client, scope, number: str, **overrides):
    payload = {"number": number, "label": "Main line", **overrides}
    return client.post(f"{TENANT}/telephony/phone-numbers", json=payload, headers=scope)


def _inbound(client, *, to: str, from_: str = "+14155550000", call_id: str = "call-1"):
    return client.post(
        f"{TELEPHONY}/inbound",
        json={"direction": "inbound", "to": to, "from": from_, "call_id": call_id},
    )


# --------------------------------------------------------------------------- #
# Channel readiness
# --------------------------------------------------------------------------- #
def test_channel_is_disabled_by_default(client):
    body = client.get(f"{TELEPHONY}/status").json()
    assert body["enabled"] is False
    assert body["ready"] is False
    # On a fresh install the provider-facing endpoints refuse to serve.
    assert _inbound(client, to="+14155551234").status_code == 503


def test_status_reports_provider_and_readiness(client, telephony_enabled):
    body = client.get(f"{TELEPHONY}/status").json()
    assert body["enabled"] is True
    assert body["provider"] == "generic_sip"
    assert body["ready"] is True
    assert body["shared_secret_required"] is False


def test_livekit_adapter_reports_why_it_is_unavailable(telephony_enabled, monkeypatch):
    """Without the LiveKit credentials the adapter says so — it never fakes it."""
    monkeypatch.setattr(settings, "livekit_url", None)
    monkeypatch.setattr(settings, "livekit_api_key", None)
    monkeypatch.setattr(settings, "livekit_api_secret", None)
    adapter = LiveKitAdapter()
    ready, reason = adapter.available()
    assert ready is False
    assert reason


def test_provider_secret_is_enforced(client, telephony_enabled):
    settings.telephony_shared_secret = "s3cret"
    assert _inbound(client, to="+14155551234").status_code == 401
    allowed = client.post(
        f"{TELEPHONY}/inbound",
        json={"to": "+14155551234"},
        headers={"X-Telephony-Secret": "s3cret"},
    )
    # Authenticated but no business is routed to that number.
    assert allowed.status_code == 404


# --------------------------------------------------------------------------- #
# Inbound call → tenant resolution → call session
# --------------------------------------------------------------------------- #
def test_inbound_call_resolves_business_from_dialed_number(
    client, register_user, create_business, telephony_enabled
):
    suite = _suite(client, register_user, create_business, email="t01@example.com", slug="t01")
    created = _register_number(client, suite["scope"], "+14155551234")
    assert created.status_code == 201, created.text

    response = _inbound(client, to="+1 (415) 555-1234")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["business_id"] == suite["business"]["id"]
    assert body["business_name"] == "Suite Business"
    assert body["receptionist_name"] == "Ava"
    assert body["direction"] == "inbound"
    assert body["call_session_id"]


def test_inbound_call_for_unknown_number_is_rejected(client, telephony_enabled):
    response = _inbound(client, to="+19995550000")
    assert response.status_code == 404
    assert "No business is routed" in response.json()["detail"]


def test_repeated_webhook_reuses_the_same_call_session(
    client, register_user, create_business, telephony_enabled
):
    suite = _suite(client, register_user, create_business, email="t02@example.com", slug="t02")
    _register_number(client, suite["scope"], "+14155552222")

    first = _inbound(client, to="+14155552222", call_id="asterisk-abc").json()
    second = _inbound(client, to="+14155552222", call_id="asterisk-abc").json()
    assert first["call_session_id"] == second["call_session_id"]


def test_inbound_without_a_dialed_number_is_rejected(client, telephony_enabled):
    response = client.post(f"{TELEPHONY}/inbound", json={"from": "+14155550000"})
    assert response.status_code == 422


# --------------------------------------------------------------------------- #
# Caller audio → shared agent engine
# --------------------------------------------------------------------------- #
def test_call_audio_books_a_real_appointment_over_the_phone_channel(
    client, register_user, create_business, telephony_enabled
):
    suite = _suite(client, register_user, create_business, email="t03@example.com", slug="t03")
    _register_number(client, suite["scope"], "+14155553333")
    day = _next_open_day()
    slot = _slots(client, "t03", suite["haircut"]["id"], day)[0]

    _use_voice(FakeSTT(text="Can I book a haircut please?"), FakeTTS())
    _use_llm(
        ScriptedLLM(
            tool(
                "create_appointment",
                service_id=suite["haircut"]["id"],
                staff_id=slot["staff_id"],
                start_at=slot["start_at"],
                customer_name="Phone Caller",
                customer_phone="+14155550000",
            ),
            say("You're booked in for a haircut."),
        )
    )

    started = _inbound(client, to="+14155553333", from_="+14155550000").json()
    turn = client.post(
        f"{TELEPHONY}/calls/{started['call_session_id']}/audio",
        content=b"telephone-audio",
        headers={"Content-Type": "audio/wav"},
    )
    assert turn.status_code == 200, turn.text
    body = turn.json()
    assert body["transcript"] == "Can I book a haircut please?"
    assert body["reply"] == "You're booked in for a haircut."
    assert body["conversation_id"]
    assert base64.b64decode(body["audio_base64"]) == b"RIFF\x00\x00\x00\x00WAVEfake"

    # The booking is real and attributed to the telephone channel.
    listing = client.get(f"{TENANT}/appointments", headers=suite["scope"])
    rows = [a for a in listing.json() if a["customer_name"] == "Phone Caller"]
    assert len(rows) == 1
    assert rows[0]["source"] == "phone"
    assert rows[0]["service_name"] == "Haircut"


def test_phone_conversation_is_recorded_on_the_phone_channel(
    client, register_user, create_business, telephony_enabled
):
    suite = _suite(client, register_user, create_business, email="t04@example.com", slug="t04")
    _register_number(client, suite["scope"], "+14155554444")
    _use_voice(FakeSTT(text="What are your opening hours?"), FakeTTS())
    _use_llm(ScriptedLLM(say("We're open 9 to 5.")))

    started = _inbound(client, to="+14155554444").json()
    client.post(
        f"{TELEPHONY}/calls/{started['call_session_id']}/audio",
        content=b"audio",
    )

    inbox = client.get(f"{TENANT}/conversations", headers=suite["scope"]).json()
    assert len(inbox) == 1
    assert inbox[0]["channel"] == "phone"
    assert inbox[0]["message_count"] == 2


def test_call_session_links_to_its_conversation(
    client, register_user, create_business, telephony_enabled
):
    suite = _suite(client, register_user, create_business, email="t05@example.com", slug="t05")
    _register_number(client, suite["scope"], "+14155555555")
    _use_voice(FakeSTT(text="Hello"), FakeTTS())
    _use_llm(ScriptedLLM(say("Hi there.")))

    started = _inbound(client, to="+14155555555").json()
    client.post(f"{TELEPHONY}/calls/{started['call_session_id']}/audio", content=b"audio")

    calls = client.get(f"{TENANT}/telephony/calls", headers=suite["scope"]).json()
    assert len(calls) == 1
    assert calls[0]["status"] == "active"
    assert calls[0]["conversation_id"]
    assert calls[0]["from_number"] == "+14155550000"


# --------------------------------------------------------------------------- #
# Termination and error handling
# --------------------------------------------------------------------------- #
def test_hangup_ends_the_call_and_its_conversation(
    client, register_user, create_business, telephony_enabled
):
    suite = _suite(client, register_user, create_business, email="t06@example.com", slug="t06")
    _register_number(client, suite["scope"], "+14155556666")
    _use_voice(FakeSTT(text="Bye"), FakeTTS())
    _use_llm(ScriptedLLM(say("Goodbye!")))

    started = _inbound(client, to="+14155556666").json()
    client.post(f"{TELEPHONY}/calls/{started['call_session_id']}/audio", content=b"audio")

    ended = client.post(f"{TELEPHONY}/calls/{started['call_session_id']}/hangup")
    assert ended.status_code == 200, ended.text
    body = ended.json()
    assert body["status"] == "ended"
    assert body["ended_at"]

    detail = client.get(
        f"{TENANT}/conversations/{body['conversation_id']}", headers=suite["scope"]
    )
    assert detail.json()["status"] == "ended"


def test_empty_audio_is_rejected(client, register_user, create_business, telephony_enabled):
    suite = _suite(client, register_user, create_business, email="t07@example.com", slug="t07")
    _register_number(client, suite["scope"], "+14155557777")
    started = _inbound(client, to="+14155557777").json()
    response = client.post(f"{TELEPHONY}/calls/{started['call_session_id']}/audio", content=b"")
    assert response.status_code == 422


def test_speech_to_text_failure_reports_service_unavailable(
    client, register_user, create_business, telephony_enabled
):
    from app.voice.stt import VoiceUnavailableError

    suite = _suite(client, register_user, create_business, email="t08@example.com", slug="t08")
    _register_number(client, suite["scope"], "+14155558888")
    _use_voice(FakeSTT(error=VoiceUnavailableError("Speech-to-text is not installed.")), FakeTTS())
    _use_llm(ScriptedLLM(say("unused")))

    started = _inbound(client, to="+14155558888").json()
    response = client.post(
        f"{TELEPHONY}/calls/{started['call_session_id']}/audio", content=b"audio"
    )
    assert response.status_code == 503
    assert "Speech-to-text is not installed" in response.json()["detail"]


def test_model_outage_reports_service_unavailable(
    client, register_user, create_business, telephony_enabled
):
    from app.ai.llm import LLMUnavailableError

    suite = _suite(client, register_user, create_business, email="t09@example.com", slug="t09")
    _register_number(client, suite["scope"], "+14155559999")
    _use_voice(FakeSTT(text="Hello"), FakeTTS())
    _use_llm(ScriptedLLM(LLMUnavailableError("ollama down")))

    started = _inbound(client, to="+14155559999").json()
    response = client.post(
        f"{TELEPHONY}/calls/{started['call_session_id']}/audio", content=b"audio"
    )
    assert response.status_code == 503
    assert "temporarily unavailable" in response.json()["detail"]


def test_unknown_call_session_is_rejected(client, telephony_enabled):
    response = client.post(
        f"{TELEPHONY}/calls/00000000-0000-0000-0000-000000000000/audio", content=b"audio"
    )
    assert response.status_code == 404


def test_outbound_requires_a_dialer_and_does_not_pretend(
    client, register_user, create_business, telephony_enabled
):
    """The generic SIP adapter cannot originate calls, so this returns 501."""
    suite = _suite(client, register_user, create_business, email="t10@example.com", slug="t10")
    _register_number(client, suite["scope"], "+14155551010", allow_outbound=True)
    response = client.post(
        f"{TELEPHONY}/outbound", json={"from": "+14155551010", "to": "+14150000000"}
    )
    assert response.status_code == 501
    assert "Outbound dialing is not configured" in response.json()["detail"]


# --------------------------------------------------------------------------- #
# Tenant isolation and management
# --------------------------------------------------------------------------- #
def test_phone_number_crud_normalizes_the_number(
    client, register_user, create_business, telephony_enabled
):
    suite = _suite(client, register_user, create_business, email="t11@example.com", slug="t11")
    created = _register_number(client, suite["scope"], "+1 (415) 555-2020")
    assert created.status_code == 201
    assert created.json()["number"] == "+14155552020"

    listing = client.get(f"{TENANT}/telephony/phone-numbers", headers=suite["scope"]).json()
    assert [n["number"] for n in listing] == ["+14155552020"]


def test_duplicate_number_is_rejected(client, register_user, create_business, telephony_enabled):
    suite = _suite(client, register_user, create_business, email="t12@example.com", slug="t12")
    _register_number(client, suite["scope"], "+14155553030")
    clash = _register_number(client, suite["scope"], "+14155553030")
    assert clash.status_code == 409


def test_phone_numbers_are_tenant_isolated(
    client, register_user, create_business, telephony_enabled
):
    suite_a = _suite(client, register_user, create_business, email="t13a@example.com", slug="t13a")
    suite_b = _suite(client, register_user, create_business, email="t13b@example.com", slug="t13b")
    record = _register_number(client, suite_a["scope"], "+14155554040").json()

    # Business B sees nothing of A's numbers…
    assert client.get(f"{TENANT}/telephony/phone-numbers", headers=suite_b["scope"]).json() == []
    # …and cannot update or delete A's number, even knowing its id.
    assert (
        client.patch(
            f"{TENANT}/telephony/phone-numbers/{record['id']}",
            json={"label": "hijacked"},
            headers=suite_b["scope"],
        ).status_code
        == 404
    )
    assert (
        client.delete(
            f"{TENANT}/telephony/phone-numbers/{record['id']}", headers=suite_b["scope"]
        ).status_code
        == 404
    )


def test_call_log_is_tenant_isolated(client, register_user, create_business, telephony_enabled):
    suite_a = _suite(client, register_user, create_business, email="t14a@example.com", slug="t14a")
    suite_b = _suite(client, register_user, create_business, email="t14b@example.com", slug="t14b")
    _register_number(client, suite_a["scope"], "+14155555050")
    _use_voice(FakeSTT(text="Hello"), FakeTTS())
    _use_llm(ScriptedLLM(say("Hi.")))
    started = _inbound(client, to="+14155555050").json()
    client.post(f"{TELEPHONY}/calls/{started['call_session_id']}/audio", content=b"audio")

    assert len(client.get(f"{TENANT}/telephony/calls", headers=suite_a["scope"]).json()) == 1
    assert client.get(f"{TENANT}/telephony/calls", headers=suite_b["scope"]).json() == []


def test_default_adapter_is_the_generic_sip_adapter(telephony_enabled):
    adapter = get_telephony_adapter()
    assert adapter.provider == "generic_sip"


def test_public_voice_channel_is_unaffected_by_telephony(client, register_user, create_business):
    """The browser-voice status endpoint never depends on the telephone channel."""
    suite = _suite(client, register_user, create_business, email="t15@example.com", slug="t15")
    response = client.get(f"{VOICE}/{suite['slug']}/voice/status")
    assert response.status_code == 200
    assert "voice_ready" in response.json()
