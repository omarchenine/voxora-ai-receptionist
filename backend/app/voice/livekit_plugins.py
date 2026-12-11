"""LiveKit Agents plugins backed by VOXORA's own local voice stack.

LiveKit ships plugins for dozens of *hosted* providers, but there is no official
Ollama / faster-whisper / Piper plugin. These thin wrappers reuse the exact local
engines already used by the WebSocket browser channel
(:mod:`app.voice.stt`, :mod:`app.voice.tts`, :class:`app.ai.llm.OllamaClient`), so
the real-time channel runs on the same free, offline stack — no paid API, no
second voice engine, no duplicated model loading.

Every class degrades honestly: when a model is missing the underlying engine
raises :class:`app.voice.stt.VoiceUnavailableError`, which LiveKit turns into a
recoverable error instead of a crash.
"""

from __future__ import annotations

import asyncio
import io
import json
import time
import wave
from typing import Any

import numpy as np
from livekit import rtc
from livekit.agents.llm.chat_context import (
    ChatContext,
    ChatMessage,
    FunctionCall,
    FunctionCallOutput,
)
from livekit.agents.llm.llm import (
    ChatChunk,
    ChoiceDelta,
    FunctionToolCall,
    LLM,
    LLMStream,
)
from livekit.agents.llm.tool_context import ToolContext as LiveKitToolContext
from livekit.agents.stt.stt import (
    SpeechData,
    SpeechEvent,
    SpeechEventType,
    STT,
    STTCapabilities,
)
from livekit.agents.tts.tts import AudioEmitter, ChunkedStream, TTS, TTSCapabilities
from livekit.agents.types import (
    DEFAULT_API_CONNECT_OPTIONS,
    NOT_GIVEN,
    APIConnectOptions,
    NotGivenOr,
)
from livekit.agents.utils import shortuuid

from app.ai.llm import OllamaClient
from app.voice.stt import FasterWhisperSTT
from app.voice.tts import PiperTTS

#: Piper's default voice (``en_US-amy-medium``) is 22.05 kHz mono.
_DEFAULT_PIPER_SAMPLE_RATE = 22050


# --------------------------------------------------------------------------- #
# Speech-to-text — faster-whisper (local)
# --------------------------------------------------------------------------- #
class VoxoraSTT(STT):
    """Non-streaming faster-whisper STT, wrapped into a stream by ``StreamAdapter``."""

    def __init__(
        self,
        *,
        model_size: str | None = None,
        vocabulary: str | None = None,
        context_turns: int = 3,
    ) -> None:
        # Local whisper is batch-only: report no streaming/interim support so the
        # session wraps it with a VAD-driven ``StreamAdapter``.
        super().__init__(
            capabilities=STTCapabilities(streaming=False, interim_results=False)
        )
        self._engine = FasterWhisperSTT(model_size)
        # Optional decoding hint (business / service / staff names) that biases
        # recognition toward the words the caller is most likely to say.
        self._vocabulary = vocabulary
        # The last few things the *caller* said, kept as extra decoding context
        # so names and numbers stay consistent across turns. Agent replies are
        # deliberately excluded: conditioning on them would bias the caller's
        # own words toward whatever the receptionist just said.
        self._context_turns = context_turns
        self._recent: list[str] = []
        #: Optional ``callback(dict)`` invoked after each transcription, used by
        #: the worker to publish real diagnostics. Never required.
        self.on_result: Any = None

    @property
    def model(self) -> str:
        return f"whisper-{self._engine.model_size}"

    @property
    def provider(self) -> str:
        return "voxora-local"

    def _prompt(self) -> str | None:
        """The decoder hint: this business's vocabulary plus recent caller turns."""
        parts = [part for part in (self._vocabulary, " ".join(self._recent)) if part]
        return " ".join(parts) or None

    async def _recognize_impl(
        self,
        buffer: Any,
        *,
        language: NotGivenOr[str] = NOT_GIVEN,
        conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS,
    ) -> SpeechEvent:
        frame = rtc.combine_audio_frames(buffer) if isinstance(buffer, list) else buffer
        if frame is None or frame.samples_per_channel == 0:
            return SpeechEvent(type=SpeechEventType.FINAL_TRANSCRIPT, alternatives=[])

        samples = np.frombuffer(frame.data, dtype=np.int16).astype(np.float32) / 32768.0
        started = time.perf_counter()
        text = await asyncio.to_thread(
            self._engine.transcribe_array,
            samples,
            frame.sample_rate,
            initial_prompt=self._prompt(),
        )
        elapsed_ms = (time.perf_counter() - started) * 1000

        if text:
            self._recent.append(text)
            del self._recent[: -self._context_turns]
        if self.on_result is not None:
            try:
                self.on_result(
                    {
                        "text": text,
                        "audio_seconds": frame.samples_per_channel / frame.sample_rate,
                        "stt_ms": round(elapsed_ms, 1),
                        # The decoder's own score for what it heard, when it has one.
                        "avg_logprob": self._engine.last_metrics.get("avg_logprob"),
                    }
                )
            except Exception:  # noqa: BLE001 - diagnostics must never break a call
                pass

        alternatives = [SpeechData(language="en", text=text)] if text else []
        return SpeechEvent(
            type=SpeechEventType.FINAL_TRANSCRIPT, alternatives=alternatives
        )


# --------------------------------------------------------------------------- #
# Text-to-speech — Piper (local)
# --------------------------------------------------------------------------- #
class VoxoraTTS(TTS):
    """Piper TTS. Renders a full WAV locally, then streams its PCM to the session."""

    def __init__(self, *, voice: str | None = None) -> None:
        self._engine = PiperTTS(voice=voice)
        super().__init__(
            capabilities=TTSCapabilities(streaming=False),
            sample_rate=_DEFAULT_PIPER_SAMPLE_RATE,
            num_channels=1,
        )

    @property
    def model(self) -> str:
        return f"piper-{self._engine.voice}"

    @property
    def provider(self) -> str:
        return "voxora-local"

    def prewarm(self) -> None:
        # Load the voice model up front so the first reply isn't delayed.
        self._engine._load()

    def synthesize(
        self, text: str, *, conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS
    ) -> ChunkedStream:
        return _VoxoraChunkedStream(
            tts=self, input_text=text, conn_options=conn_options
        )


class _VoxoraChunkedStream(ChunkedStream):
    def __init__(
        self, *, tts: TTS, input_text: str, conn_options: APIConnectOptions
    ) -> None:
        super().__init__(tts=tts, input_text=input_text, conn_options=conn_options)

    async def _run(self, output_emitter: AudioEmitter) -> None:
        wav_bytes = await asyncio.to_thread(self._tts._engine.synthesize, self._input_text)  # type: ignore[attr-defined]

        if not wav_bytes:
            output_emitter.initialize(
                request_id=shortuuid(),
                sample_rate=self._tts.sample_rate,
                num_channels=self._tts.num_channels,
                mime_type="audio/pcm",
                stream=False,
            )
            output_emitter.flush()
            return

        with wave.open(io.BytesIO(wav_bytes), "rb") as wav:
            sample_rate = wav.getframerate()
            num_channels = wav.getnchannels()
            pcm = wav.readframes(wav.getnframes())

        output_emitter.initialize(
            request_id=shortuuid(),
            sample_rate=sample_rate,
            num_channels=num_channels,
            mime_type="audio/pcm",
            stream=False,
        )
        output_emitter.push(pcm)
        output_emitter.flush()


# --------------------------------------------------------------------------- #
# LLM — Ollama (local, with native tool calling)
# --------------------------------------------------------------------------- #
class VoxoraLLM(LLM):
    """Ollama chat client exposed as a LiveKit ``LLM``."""

    def __init__(self, *, model: str | None = None) -> None:
        super().__init__()
        self._client = OllamaClient(model=model)

    @property
    def model(self) -> str:
        return self._client.model

    @property
    def provider(self) -> str:
        return "ollama"

    def chat(
        self,
        *,
        chat_ctx: ChatContext,
        tools: list[Any] | None = None,
        conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS,
        **kwargs: Any,
    ) -> LLMStream:
        return _VoxoraLLMStream(
            self,
            chat_ctx=chat_ctx,
            tools=list(tools or []),
            conn_options=conn_options,
        )


class _VoxoraLLMStream(LLMStream):
    def __init__(
        self,
        llm: LLM,
        *,
        chat_ctx: ChatContext,
        tools: list[Any],
        conn_options: APIConnectOptions,
    ) -> None:
        super().__init__(
            llm=llm, chat_ctx=chat_ctx, tools=tools, conn_options=conn_options
        )

    async def _run(self) -> None:
        client: OllamaClient = self._llm._client  # type: ignore[attr-defined]
        messages = _to_ollama_messages(self._chat_ctx)
        schemas = (
            LiveKitToolContext(self._tools).parse_function_tools("openai")
            if self._tools
            else []
        )

        # Emit text as the model produces it so the session can start speaking
        # the first sentence instead of waiting for the whole reply.
        first = True
        tool_calls: list[FunctionToolCall] = []
        async for delta in client.stream_chat(messages, schemas):
            if delta.content:
                self._event_ch.send_nowait(
                    ChatChunk(
                        id=shortuuid(),
                        delta=ChoiceDelta(
                            role="assistant" if first else None,
                            content=delta.content,
                        ),
                    )
                )
                first = False
            if delta.tool_call is not None:
                tool_calls.append(
                    FunctionToolCall(
                        name=delta.tool_call.name,
                        arguments=json.dumps(delta.tool_call.arguments),
                        call_id=shortuuid(),
                    )
                )

        if tool_calls:
            self._event_ch.send_nowait(
                ChatChunk(
                    id=shortuuid(),
                    delta=ChoiceDelta(
                        role="assistant" if first else None,
                        tool_calls=tool_calls,
                    ),
                )
            )
            first = False

        if first:
            # Always emit something so the turn completes cleanly.
            self._event_ch.send_nowait(
                ChatChunk(id=shortuuid(), delta=ChoiceDelta(role="assistant", content=""))
            )


def _to_ollama_messages(chat_ctx: ChatContext) -> list[dict[str, Any]]:
    """Convert a LiveKit ``ChatContext`` into Ollama ``/api/chat`` messages."""
    messages: list[dict[str, Any]] = []
    for item in chat_ctx.items:
        if isinstance(item, ChatMessage):
            text = item.raw_text_content
            if not text:
                continue
            role = "system" if item.role == "developer" else item.role
            messages.append({"role": role, "content": text})
        elif isinstance(item, FunctionCall):
            messages.append(
                {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {
                            "function": {
                                "name": item.name,
                                "arguments": _loads(item.arguments),
                            }
                        }
                    ],
                }
            )
        elif isinstance(item, FunctionCallOutput):
            messages.append(
                {"role": "tool", "content": item.output, "tool_name": item.name}
            )
    return messages


def _loads(value: str) -> dict[str, Any]:
    try:
        parsed = json.loads(value)
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


__all__ = ["VoxoraLLM", "VoxoraSTT", "VoxoraTTS"]
