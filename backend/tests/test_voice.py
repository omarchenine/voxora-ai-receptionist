"""Browser voice scenarios.

The heavy local models (faster-whisper, Piper) are optional installs, so these
tests inject deterministic stand-ins for speech-to-text and speech-to-speech and
assert what the *pipeline* does: it streams status, transcribes, runs the shared
agent engine, replies, and degrades gracefully when a model is missing.
"""

from __future__ import annotations

import jwt
import pytest

from app.core.config import settings
from app.main import app
from app.voice.rooms import slug_from_room
from app.voice.stt import VoiceUnavailableError, get_stt
from app.voice.tts import get_tts
from tests.test_agent import (
    ScriptedLLM,
    _next_open_day,
    _slots,
    _suite,
    _use_llm,
    say,
    tool,
)

PUBLIC = "/api/v1/public"
TENANT = "/api/v1/businesses/current"

WAV = b"RIFF\x00\x00\x00\x00WAVEfake"


class FakeSTT:
    """Deterministic speech-to-text stand-in."""

    def __init__(self, text: str = "I would like a haircut", error: Exception | None = None):
        self.text = text
        self.error = error
        self.calls: list[tuple[bytes, str | None]] = []
        self.prompts: list[str | None] = []

    def transcribe(
        self,
        audio: bytes,
        *,
        content_type: str | None = None,
        initial_prompt: str | None = None,
    ) -> str:
        if self.error is not None:
            raise self.error
        self.calls.append((audio, content_type))
        self.prompts.append(initial_prompt)
        return self.text


class FakeTTS:
    """Deterministic text-to-speech stand-in."""

    def __init__(self, audio: bytes = WAV, error: Exception | None = None):
        self.audio = audio
        self.error = error
        self.spoken: list[str] = []

    def synthesize(self, text: str) -> bytes:
        if self.error is not None:
            raise self.error
        self.spoken.append(text)
        return self.audio


def _use_voice(stt: FakeSTT, tts: FakeTTS) -> None:
    app.dependency_overrides[get_stt] = lambda: stt
    app.dependency_overrides[get_tts] = lambda: tts


def _read_until(ws, terminal: set[str], limit: int = 30) -> list[dict]:
    """Read frames until one of ``terminal`` types arrives."""
    out: list[dict] = []
    for _ in range(limit):
        message = ws.receive_json()
        out.append(message)
        if message["type"] in terminal:
            return out
    raise AssertionError(f"no terminal message from {terminal}: {out}")


def _first(messages: list[dict], kind: str) -> dict | None:
    return next((m for m in messages if m["type"] == kind), None)


# --------------------------------------------------------------------------- #
# Capability status
# --------------------------------------------------------------------------- #
def test_status_reports_local_model_availability(client, register_user, create_business):
    suite = _suite(client, register_user, create_business, email="v01@example.com", slug="v01")
    response = client.get(f"{PUBLIC}/businesses/{suite['slug']}/voice/status")
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {
        "speech_to_text",
        "text_to_speech",
        "voice_ready",
        "realtime_voice",
    }
    assert isinstance(body["voice_ready"], bool)
    assert isinstance(body["realtime_voice"], bool)
    # ``voice_ready`` tracks speech-to-text: without it a voice turn is impossible.
    assert body["voice_ready"] == body["speech_to_text"]
    # The real-time channel additionally needs the LiveKit server to be configured.
    assert body["realtime_voice"] is False or settings.realtime_voice_ready


def test_status_hidden_for_unpublished_business(client, register_user, create_business):
    headers, _ = register_user(email="v02@example.com", organization_name="Org")
    business = create_business(headers, name="Draft Co", slug="v02-draft")
    response = client.get(f"{PUBLIC}/businesses/{business['slug']}/voice/status")
    assert response.status_code == 404


# --------------------------------------------------------------------------- #
# Real-time (LiveKit) session tokens
# --------------------------------------------------------------------------- #
def _enable_realtime(monkeypatch) -> None:
    monkeypatch.setattr(settings, "voice_agent_enabled", True)
    monkeypatch.setattr(settings, "livekit_url", "wss://livekit.test")
    monkeypatch.setattr(settings, "livekit_api_key", "devkey")
    monkeypatch.setattr(settings, "livekit_api_secret", "secret")


def test_realtime_token_is_bound_to_the_business(
    client, register_user, create_business, monkeypatch
):
    """The minted token can only join this tenant's room — isolation by room name."""
    suite = _suite(client, register_user, create_business, email="v05@example.com", slug="v05")
    _enable_realtime(monkeypatch)

    response = client.post(f"{PUBLIC}/businesses/{suite['slug']}/voice/token")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["url"] == "wss://livekit.test"
    assert slug_from_room(body["room"]) == suite["slug"]

    claims = jwt.decode(body["token"], "secret", algorithms=["HS256"])
    assert claims["video"]["room"] == body["room"]
    assert claims["video"]["roomJoin"] is True


def test_realtime_token_hidden_when_disabled(client, register_user, create_business, monkeypatch):
    suite = _suite(client, register_user, create_business, email="v06@example.com", slug="v06")
    monkeypatch.setattr(settings, "voice_agent_enabled", False)
    response = client.post(f"{PUBLIC}/businesses/{suite['slug']}/voice/token")
    assert response.status_code == 503


def test_realtime_token_hidden_for_unpublished_business(client, register_user, create_business):
    headers, _ = register_user(email="v07@example.com", organization_name="Org")
    business = create_business(headers, name="Draft Co", slug="v07-draft")
    response = client.post(f"{PUBLIC}/businesses/{business['slug']}/voice/token")
    assert response.status_code == 404


# --------------------------------------------------------------------------- #
# Happy path: transcript, reply, spoken audio, persisted conversation
# --------------------------------------------------------------------------- #
def test_voice_turn_streams_transcript_reply_and_audio(client, register_user, create_business):
    _suite(client, register_user, create_business, email="v03@example.com", slug="v03")
    stt = FakeSTT(text="What time do you open on Monday?")
    tts = FakeTTS()
    _use_voice(stt, tts)
    _use_llm(ScriptedLLM(say("We open at 9am on Monday.")))

    with client.websocket_connect(f"{PUBLIC}/businesses/v03/voice") as ws:
        assert ws.receive_json() == {"type": "ready"}
        ws.send_bytes(b"recorded-audio")
        messages = _read_until(ws, {"done"})

    states = [m["state"] for m in messages if m["type"] == "status"]
    assert states == ["transcribing", "thinking", "speaking"]
    assert _first(messages, "transcript")["text"] == "What time do you open on Monday?"
    assert _first(messages, "reply")["text"] == "We open at 9am on Monday."
    audio = _first(messages, "audio")
    assert audio is not None and audio["mime"] == "audio/wav"
    done = _first(messages, "done")
    assert done["escalated"] is False and done["conversation_id"]
    # The real audio bytes reached the STT engine (no content-type assumed).
    assert stt.calls == [(b"recorded-audio", None)]
    assert tts.spoken == ["We open at 9am on Monday."]


def test_voice_booking_creates_real_appointment(client, register_user, create_business):
    suite = _suite(client, register_user, create_business, email="v04@example.com", slug="v04")
    day = _next_open_day()
    slot = _slots(client, "v04", suite["haircut"]["id"], day)[0]

    _use_voice(FakeSTT(text="Book me in for a haircut please"), FakeTTS())
    _use_llm(
        ScriptedLLM(
            tool(
                "create_appointment",
                service_id=suite["haircut"]["id"],
                staff_id=slot["staff_id"],
                start_at=slot["start_at"],
                customer_name="Voice Caller",
                customer_phone="+15550001111",
            ),
            say("You're booked for a haircut."),
        )
    )

    with client.websocket_connect(f"{PUBLIC}/businesses/v04/voice") as ws:
        ws.receive_json()
        ws.send_bytes(b"audio")
        messages = _read_until(ws, {"done"})
    assert _first(messages, "reply")["text"] == "You're booked for a haircut."

    # The booking is real: it shows up in the owner's appointment list…
    listing = client.get(f"{TENANT}/appointments", headers=suite["scope"])
    assert listing.status_code == 200, listing.text
    rows = [a for a in listing.json() if a["customer_name"] == "Voice Caller"]
    assert len(rows) == 1
    # …and it is attributed to the AI voice channel, not the web form.
    assert rows[0]["source"] == "ai_voice"
    assert rows[0]["service_name"] == "Haircut"


def test_voice_conversation_is_recorded_with_browser_voice_channel(
    client, register_user, create_business
):
    suite = _suite(client, register_user, create_business, email="v05@example.com", slug="v05")
    _use_voice(FakeSTT(text="Hello there"), FakeTTS())
    _use_llm(ScriptedLLM(say("Hi! How can I help?")))

    with client.websocket_connect(f"{PUBLIC}/businesses/v05/voice") as ws:
        ws.receive_json()
        ws.send_bytes(b"audio")
        _read_until(ws, {"done"})

    inbox = client.get(f"{TENANT}/conversations", headers=suite["scope"])
    assert inbox.status_code == 200, inbox.text
    rows = inbox.json()
    assert len(rows) == 1
    assert rows[0]["channel"] == "browser_voice"
    assert rows[0]["message_count"] == 2


# --------------------------------------------------------------------------- #
# Speech recognition vocabulary hints
# --------------------------------------------------------------------------- #
def test_voice_turn_biases_recognition_with_the_business_vocabulary(
    client, register_user, create_business
):
    """The pipeline hands STT the business's own names and terms as a hint."""
    _suite(client, register_user, create_business, email="v12@example.com", slug="v12")
    stt = FakeSTT(text="Can I book a haircut with Adam?")
    _use_voice(stt, FakeTTS())
    _use_llm(ScriptedLLM(say("Of course.")))

    with client.websocket_connect(f"{PUBLIC}/businesses/v12/voice") as ws:
        ws.receive_json()
        ws.send_bytes(b"audio")
        _read_until(ws, {"done"})

    assert len(stt.prompts) == 1
    prompt = stt.prompts[0]
    assert prompt is not None
    assert "Suite Business" in prompt
    assert "Haircut" in prompt and "Beard Trim" in prompt
    assert "Adam" in prompt


def test_transcribe_forwards_the_vocabulary_hint(monkeypatch):
    """Both transcription paths pass the hint to faster-whisper's decoder."""
    import numpy as np

    from app.voice import stt as stt_module

    captured: dict = {}

    class _FakeModel:
        def transcribe(self, audio, **kwargs):  # noqa: ANN001
            captured.update(kwargs)
            return [], None

    engine = stt_module.FasterWhisperSTT("tiny")
    monkeypatch.setattr(engine, "_load", lambda: _FakeModel())

    engine.transcribe(b"audio-bytes", initial_prompt="Book a beard trim")
    assert captured["initial_prompt"] == "Book a beard trim"

    engine.transcribe_array(
        np.zeros(16000, dtype="float32"), 16000, initial_prompt="Ask for Adam"
    )
    assert captured["initial_prompt"] == "Ask for Adam"


# --------------------------------------------------------------------------- #
# Graceful degradation
# --------------------------------------------------------------------------- #
def test_voice_reports_unavailable_speech_to_text(client, register_user, create_business):
    _suite(client, register_user, create_business, email="v06@example.com", slug="v06")
    _use_voice(FakeSTT(error=VoiceUnavailableError("Speech-to-text is not installed.")), FakeTTS())
    _use_llm(ScriptedLLM(say("unused")))

    with client.websocket_connect(f"{PUBLIC}/businesses/v06/voice") as ws:
        ws.receive_json()
        ws.send_bytes(b"audio")
        messages = _read_until(ws, {"unavailable"})

    unavailable = _first(messages, "unavailable")
    assert "Speech-to-text is not installed" in unavailable["message"]
    assert _first(messages, "done") is None


def test_voice_without_tts_still_returns_text_reply(client, register_user, create_business):
    _suite(client, register_user, create_business, email="v07@example.com", slug="v07")
    _use_voice(
        FakeSTT(text="Do you take walk-ins?"),
        FakeTTS(error=VoiceUnavailableError("Piper voice model not found.")),
    )
    _use_llm(ScriptedLLM(say("We do take walk-ins before 11am.")))

    with client.websocket_connect(f"{PUBLIC}/businesses/v07/voice") as ws:
        ws.receive_json()
        ws.send_bytes(b"audio")
        messages = _read_until(ws, {"done"})

    assert _first(messages, "reply")["text"] == "We do take walk-ins before 11am."
    assert _first(messages, "audio") is None
    notice = _first(messages, "notice")
    assert notice is not None and "Piper voice model not found" in notice["message"]
    assert _first(messages, "done") is not None


def test_voice_empty_transcript_asks_to_repeat_without_calling_agent(
    client, register_user, create_business
):
    _suite(client, register_user, create_business, email="v08@example.com", slug="v08")
    _use_voice(FakeSTT(text=""), FakeTTS())
    llm = ScriptedLLM(say("unused"))
    _use_llm(llm)

    with client.websocket_connect(f"{PUBLIC}/businesses/v08/voice") as ws:
        ws.receive_json()
        ws.send_bytes(b"silence")
        messages = _read_until(ws, {"done"})

    assert "say it again" in _first(messages, "reply")["text"]
    assert _first(messages, "transcript") is None
    assert llm.calls == []


def test_voice_model_unavailable_reports_error(client, register_user, create_business):
    from app.ai.llm import LLMUnavailableError

    _suite(client, register_user, create_business, email="v09@example.com", slug="v09")
    _use_voice(FakeSTT(text="Hello"), FakeTTS())
    _use_llm(ScriptedLLM(LLMUnavailableError("ollama down")))

    with client.websocket_connect(f"{PUBLIC}/businesses/v09/voice") as ws:
        ws.receive_json()
        ws.send_bytes(b"audio")
        messages = _read_until(ws, {"error"})

    error = _first(messages, "error")
    assert "temporarily unavailable" in error["message"]


# --------------------------------------------------------------------------- #
# Session control
# --------------------------------------------------------------------------- #
def test_end_conversation_marks_it_ended(client, register_user, create_business):
    suite = _suite(client, register_user, create_business, email="v10@example.com", slug="v10")
    _use_voice(FakeSTT(text="Hi"), FakeTTS())
    _use_llm(ScriptedLLM(say("Hello, how can I help?")))

    with client.websocket_connect(f"{PUBLIC}/businesses/v10/voice") as ws:
        ws.receive_json()
        ws.send_bytes(b"audio")
        _read_until(ws, {"done"})
        ws.send_json({"type": "end"})
        ended = _read_until(ws, {"ended"})[-1]

    conversation_id = ended["conversation_id"]
    assert conversation_id

    detail = client.get(
        f"{TENANT}/conversations/{conversation_id}", headers=suite["scope"]
    )
    assert detail.status_code == 200, detail.text
    assert detail.json()["status"] == "ended"


def test_unpublished_business_voice_socket_is_rejected(client, register_user, create_business):
    headers, _ = register_user(email="v11@example.com", organization_name="Org")
    business = create_business(headers, name="Draft Co", slug="v11-draft")

    # The server closes the handshake when the booking page is not public.
    with pytest.raises(Exception):
        with client.websocket_connect(
            f"{PUBLIC}/businesses/{business['slug']}/voice"
        ) as ws:
            ws.receive_json()
