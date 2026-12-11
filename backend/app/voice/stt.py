"""Local speech-to-text using faster-whisper.

No cloud service is involved — the model runs on the local machine. It is loaded
lazily the first time it is needed and cached for the process lifetime. When the
optional dependency is not installed, :class:`VoiceUnavailableError` is raised so
the API can degrade gracefully instead of failing with an opaque error.
"""

from __future__ import annotations

import importlib.util
import io
from typing import Any, Protocol

from app.core.config import settings


class VoiceUnavailableError(RuntimeError):
    """Raised when a local speech model is not installed or cannot run."""


class SpeechToText(Protocol):
    """Transcribes one chunk of recorded audio to plain text."""

    def transcribe(
        self,
        audio: bytes,
        *,
        content_type: str | None = None,
        initial_prompt: str | None = None,
    ) -> str: ...


class FasterWhisperSTT:
    """faster-whisper backed transcription (fully local)."""

    def __init__(self, model_size: str | None = None) -> None:
        self.model_size = model_size or settings.whisper_model
        self._model = None
        #: Metrics from the most recent :meth:`transcribe_array` call, for the
        #: developer diagnostics panel. Empty until a transcription has run.
        self.last_metrics: dict[str, Any] = {}

    def _load(self):
        if self._model is None:
            try:
                from faster_whisper import WhisperModel
            except ImportError as exc:  # pragma: no cover - depends on local install
                raise VoiceUnavailableError(
                    "Speech-to-text is not installed. Run "
                    "`uv pip install --python .venv/bin/python faster-whisper` to enable "
                    "browser voice."
                ) from exc
            # ``device="auto"`` prefers Apple Silicon / CUDA, then falls back to CPU.
            self._model = WhisperModel(
                self.model_size, device="auto", compute_type="int8"
            )
        return self._model

    @staticmethod
    def _spoken_language(language: str | None) -> str | None:
        """Resolve the language to decode in.

        The configured language wins unless a caller asks for something else.
        An empty setting means "let whisper decide", which is only sensible for a
        genuinely multilingual deployment.
        """
        return language or (settings.whisper_language or None)

    def transcribe(
        self,
        audio: bytes,
        *,
        content_type: str | None = None,
        initial_prompt: str | None = None,
    ) -> str:
        if not audio:
            return ""
        model = self._load()
        # faster-whisper decodes the container (webm/ogg/wav) via PyAV, so the
        # browser's recorded blob can be passed straight through. The optional
        # ``initial_prompt`` biases decoding toward the business's own vocabulary.
        # This channel's recording can include silence, so the built-in VAD runs
        # with padding that keeps short words from being trimmed off the ends.
        segments, _info = model.transcribe(
            io.BytesIO(audio),
            language=self._spoken_language(None),
            beam_size=settings.whisper_beam_size,
            temperature=0.0,
            vad_filter=True,
            vad_parameters={
                "min_silence_duration_ms": settings.whisper_vad_min_silence_ms,
                "speech_pad_ms": settings.whisper_vad_speech_pad_ms,
            },
            initial_prompt=initial_prompt,
        )
        return " ".join(segment.text.strip() for segment in segments).strip()

    def transcribe_array(
        self,
        audio,
        sample_rate: int,
        *,
        language: str | None = None,
        initial_prompt: str | None = None,
    ) -> str:
        """Transcribe in-memory mono float32 audio (used by the streaming channel).

        The real-time channel feeds already VAD-segmented PCM, so the extra VAD
        pass is skipped. The language is pinned and a beam search is used: short
        utterances are exactly where greedy decoding and automatic language
        detection go wrong. ``initial_prompt`` biases the decoder toward names and
        business terms the caller is likely to say without ever appearing in the
        transcript.
        """
        if audio is None or len(audio) == 0:
            return ""
        model = self._load()
        segments, _info = model.transcribe(
            audio,
            language=self._spoken_language(language),
            beam_size=settings.whisper_beam_size,
            temperature=0.0,
            vad_filter=False,
            # We have no use for word timings here and skipping them is cheaper.
            without_timestamps=True,
            # Context is carried explicitly through ``initial_prompt`` so the
            # decoder never loops on its own previous output.
            condition_on_previous_text=False,
            initial_prompt=initial_prompt,
        )
        texts: list[str] = []
        logprobs: list[float] = []
        for segment in segments:
            piece = segment.text.strip()
            if piece:
                texts.append(piece)
            # ``avg_logprob`` is the decoder's own score for the segment: a real
            # signal we can report, not an invented confidence percentage.
            if segment.avg_logprob is not None:
                logprobs.append(segment.avg_logprob)
        self.last_metrics = {
            "segments": len(texts),
            "avg_logprob": (sum(logprobs) / len(logprobs)) if logprobs else None,
        }
        return " ".join(texts).strip()


def faster_whisper_available() -> bool:
    """Whether the optional faster-whisper dependency is importable."""
    return importlib.util.find_spec("faster_whisper") is not None


def get_stt() -> SpeechToText:
    """FastAPI dependency for the speech-to-text engine."""
    return FasterWhisperSTT()
