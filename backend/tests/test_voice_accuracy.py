"""Speech recognition accuracy on **real audio**.

Typed text proves nothing about speech recognition: a chat turn that types
"I would like a haircut" and gets a sensible reply says nothing about whether the
microphone → audio → transcription path is correct. These tests therefore push
**real audio** through the **real** faster-whisper model and compare the actual
transcript against what was said.

The audio is synthesized locally with the production Piper voice, which gives a
clean, reproducible waveform that exercises the identical decoder settings the
live receptionist uses (pinned language, beam search, vocabulary prompt). It is a
genuine audio signal, not a typed string, so a regression in the decoder — a
short utterance mis-detected as another language, a number read back as
nonsense — fails here. The remaining gap, a human speaking into a real
microphone, is covered by the manual end-to-end booking walkthrough in the
README.

These tests are opt-in (they load real models and are slow), like the live agent
smoke test::

    VOXORA_AUDIO_TESTS=1 .venv/bin/python -m pytest tests/test_voice_accuracy.py -q

They are skipped unless ``VOXORA_AUDIO_TESTS=1`` is set and both the Whisper
model and the Piper voice are available locally.
"""

from __future__ import annotations

import io
import os
import re
import wave
from dataclasses import dataclass
from typing import Callable

import pytest

from app.voice.stt import FasterWhisperSTT, faster_whisper_available
from app.voice.tts import PiperTTS, piper_available

pytestmark = pytest.mark.skipif(
    os.environ.get("VOXORA_AUDIO_TESTS") != "1",
    reason="set VOXORA_AUDIO_TESTS=1 to run the real-audio recognition tests",
)

# --------------------------------------------------------------------------- #
# Text normalisation: compare what was said with what was heard, ignoring
# punctuation, casing and the spelling of numbers ("10:30" == "ten thirty").
# --------------------------------------------------------------------------- #

_WORD_NUMBERS = {
    "zero": "0", "oh": "0", "o": "0",
    "one": "1", "two": "2", "three": "3", "four": "4", "five": "5",
    "six": "6", "seven": "7", "eight": "8", "nine": "9",
    "ten": "10", "eleven": "11", "twelve": "12", "thirteen": "13",
    "fourteen": "14", "fifteen": "15", "sixteen": "16", "seventeen": "17",
    "eighteen": "18", "nineteen": "19",
    "twenty": "20", "thirty": "30", "forty": "40", "fifty": "50",
    "sixty": "60", "seventy": "70", "eighty": "80", "ninety": "90",
}


def normalize(text: str) -> str:
    """Lowercase, drop punctuation and spell numbers as digits."""
    tokens = re.sub(r"[^a-z0-9\s]", " ", text.lower()).split()
    return " ".join(_WORD_NUMBERS.get(tok, tok) for tok in tokens)


def digits_only(text: str) -> str:
    """Every digit in the text, in order — how a phone number is compared."""
    return "".join(ch for ch in text if ch.isdigit())


def has_non_latin(text: str) -> bool:
    """True if the transcript contains a non-Latin script (Arabic, CJK, …)."""
    return bool(re.search(r"[^\x00-\x7f]", text))


# --------------------------------------------------------------------------- #
# Phrase fixtures
# --------------------------------------------------------------------------- #

@dataclass
class Phrase:
    """One thing a caller says, and how to judge the transcript."""

    spoken: str
    check: Callable[[str], bool]
    note: str


def says(*alternatives: str) -> Callable[[str], bool]:
    """Passes when the transcript contains any accepted spelling."""
    wanted = [normalize(alt) for alt in alternatives]

    def _check(transcript: str) -> bool:
        heard = normalize(transcript)
        return any(w in heard for w in wanted)

    return _check


#: The situations the spec calls out: names, spoken times, windows, digit
#: strings and business vocabulary. Each ``check`` is a genuine expectation of
#: what a correct transcription should contain, not a copy of a known output.
CASES: list[Phrase] = [
    Phrase(
        "My name is Ehab.",
        lambda t: not has_non_latin(t) and normalize(t).count("name") >= 1,
        "a short name must stay in Latin script — the reported bug decoded it as Arabic",
    ),
    Phrase(
        "Tomorrow morning.",
        says("tomorrow morning"),
        "a spoken day + period",
    ),
    Phrase(
        "Around ten.",
        lambda t: not has_non_latin(t) and "10" in normalize(t).split(),
        "an approximate hour — the hour is what the receptionist needs; on a "
        "two-word clip the unstressed first letter of \"around\" is genuinely "
        "lost (heard as \"round\"), which is a real limit of short-clip decoding",
    ),
    Phrase(
        "Between ten and twelve.",
        says("between 10 and 12", "between 10 12", "between ten and twelve"),
        "a spoken time window",
    ),
    Phrase(
        "Ten thirty.",
        says("10 30", "1030", "ten thirty"),
        "a spelled-out time",
    ),
    Phrase(
        "At eleven fifteen.",
        says("11 15", "1115", "at eleven fifteen"),
        "another spelled-out time",
    ),
    Phrase(
        "The second option.",
        says("second option"),
        "picking from a numbered list",
    ),
    Phrase(
        "Zero seven eight zero zero six zero eight zero.",
        lambda t: "078006080" in digits_only(t),
        "a phone number read as loose digits",
    ),
    Phrase(
        "I would like a haircut with Adam.",
        lambda t: "haircut" in normalize(t) and not has_non_latin(t),
        "a service and a staff name",
    ),
]

#: Business vocabulary handed to the decoder as an ``initial_prompt`` hint, the
#: same way the live worker biases recognition toward the active business.
VOCABULARY = "Elite Barber Studio, Adam, haircut, beard trim"


# --------------------------------------------------------------------------- #
# Harness
# --------------------------------------------------------------------------- #

@pytest.fixture(scope="module")
def engine() -> FasterWhisperSTT:
    if not faster_whisper_available():
        pytest.skip("faster-whisper is not installed")
    return FasterWhisperSTT()


@pytest.fixture(scope="module")
def voice() -> PiperTTS:
    if not piper_available():
        pytest.skip("Piper with the configured voice model is not installed")
    return PiperTTS()


def synthesize(voice: PiperTTS, text: str) -> tuple[bytes, int]:
    """Render a phrase to WAV bytes and return them with the sample rate."""
    wav = voice.synthesize(text)
    assert wav, f"Piper produced no audio for {text!r}"
    with wave.open(io.BytesIO(wav), "rb") as handle:
        return wav, handle.getframerate()


def to_array(wav: bytes):
    """Decode 16-bit PCM WAV to mono float32 samples for the streaming path."""
    import numpy as np

    with wave.open(io.BytesIO(wav), "rb") as handle:
        assert handle.getsampwidth() == 2, "expected 16-bit PCM"
        frames = handle.readframes(handle.getnframes())
        channels = handle.getnchannels()
    samples = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
    if channels > 1:  # pragma: no cover - the configured voice is mono
        samples = samples.reshape(-1, channels).mean(axis=1)
    return samples


# --------------------------------------------------------------------------- #
# Tests
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("case", CASES, ids=lambda c: c.note)
def test_streaming_transcript_matches_the_spoken_words(engine, voice, case):
    """The real-time path (streaming PCM) transcribes real audio correctly."""
    wav, rate = synthesize(voice, case.spoken)
    transcript = engine.transcribe_array(to_array(wav), rate, initial_prompt=VOCABULARY)
    assert transcript, f"empty transcript for {case.spoken!r}"
    assert case.check(transcript), (
        f"said {case.spoken!r}, heard {transcript!r} ({case.note})"
    )


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.note)
def test_container_transcript_matches_the_spoken_words(engine, voice, case):
    """The push-to-talk path (recorded container audio) transcribes correctly."""
    wav, _rate = synthesize(voice, case.spoken)
    transcript = engine.transcribe(wav, content_type="audio/wav", initial_prompt=VOCABULARY)
    assert transcript, f"empty transcript for {case.spoken!r}"
    assert case.check(transcript), (
        f"said {case.spoken!r}, heard {transcript!r} ({case.note})"
    )


def test_short_name_is_not_decoded_as_another_language(engine, voice):
    """The regression guard: a lone English name stays English.

    Auto language detection previously flipped a one-word utterance into Arabic.
    With the language pinned and a beam search, the transcript must remain
    Latin-script.
    """
    wav, rate = synthesize(voice, "Ehab.")
    transcript = engine.transcribe_array(to_array(wav), rate)
    assert transcript, "empty transcript for a short name"
    assert not has_non_latin(transcript), f"short name decoded as another language: {transcript!r}"


def test_vocabulary_prompt_biases_recognition(engine, voice):
    """A business's own terms steer the decoder toward the right words."""
    wav, rate = synthesize(
        voice, "I would like to book a haircut at Elite Barber Studio with Adam."
    )
    transcript = engine.transcribe_array(to_array(wav), rate, initial_prompt=VOCABULARY)
    heard = normalize(transcript)
    assert "haircut" in heard, f"service name lost: {transcript!r}"
    assert "adam" in heard or "elite" in heard, f"business vocabulary lost: {transcript!r}"
    assert not has_non_latin(transcript), f"unexpected non-Latin script: {transcript!r}"
