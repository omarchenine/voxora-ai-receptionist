"""Local text-to-speech using Piper.

Piper renders speech offline. The voice model (``.onnx`` + ``.onnx.json``) is
loaded lazily. When Piper or the voice model is missing,
:class:`app.voice.stt.VoiceUnavailableError` is raised so the caller can fall
back to showing the reply as text instead of pretending it was spoken.
"""

from __future__ import annotations

import importlib.util
import io
import wave
from pathlib import Path
from typing import Protocol

from app.core.config import settings
from app.voice.stt import VoiceUnavailableError

WAV_MIME = "audio/wav"

# backend/app/voice/tts.py -> parents[2] == backend/
_BACKEND_DIR = Path(__file__).resolve().parents[2]


class TextToSpeech(Protocol):
    """Renders text to spoken audio."""

    def synthesize(self, text: str) -> bytes: ...


class PiperTTS:
    """Piper backed speech synthesis (fully local)."""

    def __init__(self, model_path: str | None = None, voice: str | None = None) -> None:
        self.voice = voice or settings.piper_voice
        configured = model_path or settings.piper_model_path
        self.model_path = Path(configured) if configured else self._default_model_path()
        self._voice = None
        self._syn_config = None

    def _default_model_path(self) -> Path:
        return _BACKEND_DIR / "models" / "piper" / f"{self.voice}.onnx"

    def _load(self):
        if self._voice is None:
            # ``piper-tts`` ships the module as ``piper_tts`` (>= 1.3); older
            # releases exposed it as ``piper``. Support both.
            try:
                from piper_tts import PiperVoice
            except ImportError:
                try:
                    from piper import PiperVoice
                except ImportError as exc:  # pragma: no cover - depends on local install
                    raise VoiceUnavailableError(
                        "Text-to-speech is not installed. Run "
                        "`uv pip install --python .venv/bin/python piper-tts` to enable "
                        "spoken replies."
                    ) from exc
            if not self.model_path.exists():
                raise VoiceUnavailableError(
                    f"Piper voice model not found at {self.model_path}. Download "
                    f"{self.voice}.onnx and {self.voice}.onnx.json into that folder "
                    "(see README) — the reply is shown as text until then."
                )
            self._voice = PiperVoice.load(str(self.model_path))
        return self._voice

    def _synthesis_config(self):
        """Speed and pacing for the voice.

        Piper's own default inserts no silence between sentences, which makes a
        multi-sentence reply run together; a short pause reads like a person
        taking a breath. Older ``piper`` releases predate ``SynthesisConfig``, so
        this degrades to ``None`` (Piper's defaults) rather than failing.
        """
        if self._syn_config is None:
            try:
                from piper_tts import SynthesisConfig

                self._syn_config = SynthesisConfig(
                    length_scale=settings.piper_length_scale,
                    sentence_silence=settings.piper_sentence_silence,
                )
            except ImportError:
                self._syn_config = False
        return self._syn_config or None

    def synthesize(self, text: str) -> bytes:
        text = text.strip()
        if not text:
            return b""
        voice = self._load()
        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as wav_file:
            voice.synthesize_wav(
                text, wav_file, syn_config=self._synthesis_config()
            )
        return buffer.getvalue()


def piper_available(model_path: str | None = None) -> bool:
    """Whether Piper and the configured voice model are both present."""
    if (
        importlib.util.find_spec("piper_tts") is None
        and importlib.util.find_spec("piper") is None
    ):
        return False
    configured = model_path or settings.piper_model_path
    path = Path(configured) if configured else _BACKEND_DIR / "models" / "piper" / (
        f"{settings.piper_voice}.onnx"
    )
    return path.exists()


def get_tts() -> TextToSpeech:
    """FastAPI dependency for the speech synthesis engine."""
    return PiperTTS()
