"""Application configuration loaded from environment variables / .env files."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Annotated

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

# backend/app/core/config.py -> parents[2] == backend/
BACKEND_DIR = Path(__file__).resolve().parents[2]
# repo root (contains docker-compose.yml and .env)
ROOT_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(ROOT_DIR / ".env", BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- Core ---
    environment: str = "development"
    debug: bool = True
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    project_name: str = "VOXORA"
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )

    # --- Security ---
    secret_key: str = "dev-insecure-change-me"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 60 * 24 * 7

    # --- Database ---
    database_url: str = "postgresql+psycopg://voxora:voxora@localhost:5432/voxora"
    postgres_user: str = "voxora"
    postgres_password: str = "voxora"
    postgres_db: str = "voxora"
    postgres_host: str = "localhost"
    postgres_port: int = 5432

    # --- Redis ---
    redis_url: str = "redis://localhost:6379/0"

    # --- Local AI ---
    ollama_base_url: str = "http://localhost:11434"
    # A small model keeps a spoken turn responsive on CPU/laptop-class hardware;
    # a 4B reasoning model can take over a minute per tool call.
    ollama_model: str = "llama3.2:3b"
    # Keep a generous ceiling: the timeout is a safety net, not a target latency.
    ollama_request_timeout_seconds: float = 300.0
    # Reasoning models (e.g. Qwen3) can emit a "thinking" phase that adds latency
    # without helping tool-calling; off by default.
    ollama_think: bool = False
    agent_max_tool_iterations: int = 6
    agent_history_messages: int = 20

    # --- Voice ---
    # Recognition quality matters more than raw speed: ``small`` is a clear step
    # up from ``base`` on names, numbers and accented speech, and still runs
    # comfortably on laptop-class CPUs with int8. Override with WHISPER_MODEL.
    whisper_model: str = "small"
    # Pin the spoken language. Without this, a short utterance that is just a
    # name ("Ehab") can be auto-detected as another language (Arabic, in
    # testing) and come back as unreadable script. Set to an empty string to
    # fall back to whisper's automatic detection for genuinely multilingual use.
    whisper_language: str | None = "en"
    # Decoder beam width: 1 is greedy (fastest, least accurate), 5 is a good
    # accuracy/latency balance for the short utterances a phone call produces.
    whisper_beam_size: int = 5
    # faster-whisper's own VAD runs only on the push-to-talk channel, where a
    # recording can include leading/trailing silence. The padding keeps the
    # start and end of short words from being trimmed off.
    whisper_vad_min_silence_ms: int = 500
    whisper_vad_speech_pad_ms: int = 600
    piper_voice: str = "en_US-amy-medium"
    # Speaking rate: 1.0 is the voice's own default, larger is slower. A touch
    # slower reads more clearly on a call.
    piper_length_scale: float = 1.0
    # Silence inserted between sentences. Piper's default of 0.0 runs sentences
    # together; a short pause sounds like a person taking a breath.
    piper_sentence_silence: float = 0.2
    # Optional explicit path to a Piper ``.onnx`` voice model. When unset the
    # loader looks for ``backend/models/piper/<piper_voice>.onnx``.
    piper_model_path: str | None = None

    # --- Real-time browser voice agent (LiveKit + WebRTC) ---
    # Off by default: the booking page only offers the low-latency, interruptible
    # voice conversation once a LiveKit server is running and its credentials are
    # configured below. The WebSocket push-to-talk channel keeps working either way.
    voice_agent_enabled: bool = False
    # How long a customer's join token stays valid (also bounds the session).
    livekit_room_ttl_seconds: int = 3600

    # --- Telephony ---
    # Off by default: the PBX-facing endpoints refuse to serve until an operator
    # explicitly enables the channel and maps phone numbers to businesses.
    telephony_enabled: bool = False
    # "generic_sip" (Asterisk / any SIP gateway posting audio over HTTP) or
    # "livekit" (LiveKit SIP / Agents).
    telephony_provider: str = "generic_sip"
    # Shared secret the PBX must present in ``X-Telephony-Secret`` on every call
    # to the telephony endpoints. When unset the endpoints are only reachable
    # while ``telephony_enabled`` is true.
    telephony_shared_secret: str | None = None
    # LiveKit SIP credentials (only used when ``telephony_provider == "livekit"``).
    # Render injects these at runtime; fall back to local dev defaults
    database_url: str | None = Field(default="postgresql+psycopg://voxora:voxora@localhost:5432/voxora", alias="DATABASE_URL")
    redis_url: str | None = Field(default="redis://localhost:6379/0", alias="REDIS_URL")
    livekit_url: str | None = Field(default=None, alias="LIVEKIT_URL")
    livekit_api_key: str | None = None
    livekit_api_secret: str | None = None

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        """Allow CORS_ORIGINS to be provided as a comma separated string."""
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @property
    def is_production(self) -> bool:
        return self.environment.lower() in {"production", "prod"}

    @property
    def livekit_configured(self) -> bool:
        """Whether a LiveKit server URL and credentials are all present."""
        return bool(self.livekit_url and self.livekit_api_key and self.livekit_api_secret)

    @property
    def realtime_voice_ready(self) -> bool:
        """Whether the real-time browser voice agent can be offered."""
        return self.voice_agent_enabled and self.livekit_configured


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
