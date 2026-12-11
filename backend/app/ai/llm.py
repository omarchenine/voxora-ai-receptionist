"""Local LLM access.

The agent talks to a locally running Ollama server. Nothing here calls a paid
or cloud inference API. When Ollama is not reachable the client raises
:class:`LLMUnavailableError`; callers surface that honestly instead of inventing
an answer.
"""

from __future__ import annotations

import json
import re
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

from app.core.config import settings


class LLMUnavailableError(RuntimeError):
    """Raised when the local model server cannot be reached or answers badly."""


#: Close tags that some reasoning models (e.g. Qwen3) emit around their
#: chain-of-thought. Even with ``think: false`` a model may place its scratchpad
#: inside ``content`` ahead of the answer, so we always drop anything up to the
#: last close tag before returning the user-facing text.
_REASONING_CLOSE_TAGS = ("</think>", "</thinking>")


def strip_reasoning(content: str) -> str:
    """Return only the user-facing answer, dropping any leaked reasoning."""
    text = content.strip()
    if not text:
        return text
    cut = -1
    for tag in _REASONING_CLOSE_TAGS:
        found = text.rfind(tag)
        if found != -1:
            cut = max(cut, found + len(tag))
    if cut > 0:
        text = text[cut:].strip()
    return text


@dataclass
class LLMToolCall:
    name: str
    arguments: dict[str, Any] = field(default_factory=dict)


@dataclass
class LLMResponse:
    content: str
    tool_calls: list[LLMToolCall] = field(default_factory=list)


@dataclass
class LLMStreamDelta:
    """One incremental piece of a streamed reply: text and/or a finished tool call."""

    content: str = ""
    tool_call: LLMToolCall | None = None


def _parse_tool_call(call: dict[str, Any]) -> LLMToolCall | None:
    function = call.get("function") or {}
    name = function.get("name")
    if not name:
        return None
    arguments = function.get("arguments") or {}
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments)
        except ValueError:
            arguments = {}
    if not isinstance(arguments, dict):
        arguments = {}
    return LLMToolCall(name=name, arguments=arguments)


def _coerce_text_tool_call(value: Any) -> LLMToolCall | None:
    """Read one tool call written as JSON, in either common shape.

    Accepts llama3.2's native ``{"name": ..., "parameters": {...}}`` and the
    OpenAI-style ``{"function": {"name": ..., "arguments": {...}}}``.
    """
    if not isinstance(value, dict):
        return None
    name = value.get("name")
    arguments: Any = value.get("parameters")
    if name is None and isinstance(value.get("function"), dict):
        function = value["function"]
        name = function.get("name")
        arguments = function.get("arguments", function.get("parameters"))
    if not isinstance(name, str) or not name:
        return None
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments)
        except ValueError:
            arguments = {}
    if not isinstance(arguments, dict):
        arguments = {}
    return LLMToolCall(name=name, arguments=arguments)


#: A bare (unquoted) object key, e.g. the ``service_id`` in
#: ``{...,customer_phone:"",service_id:"x"}``. The trailing quote is optional
#: because the model sometimes writes ``service_id":"x"`` - a bare key with a
#: stray closing quote - which is just as invalid.
_BARE_KEY = re.compile(r'([{,]\s*)([A-Za-z_][A-Za-z0-9_]*)"?(\s*:)')
#: A comma left before a closing brace/bracket.
_TRAILING_COMMA = re.compile(r",\s*([}\]])")
#: A key whose colon was dropped entirely, e.g. the ``parameters`` in
#: ``{"name":"x","parameters{...}}`` - a key with no ``:`` before an object or
#: array value. The surrounding quotes are optional because the model often
#: writes the opening quote but not the closing one (``,"parameters{``); the key
#: is re-quoted cleanly on repair. Observed verbatim from llama3.2 on a slow
#: turn; left unrepaired the whole call was spoken to the caller as raw JSON.
#: Anchored to a key position (just after ``{`` or ``,``) so it never touches a
#: value.
_MISSING_COLON = re.compile(r'([{,]\s*)"?([A-Za-z_][A-Za-z0-9_]*)"?\s*(?=[{\[])')


def _repair_json(text: str) -> str:
    """Fix the slips a small model makes when hand-writing a tool call.

    llama3.2 sometimes forgets to quote a key (``,service_id:``), drops the
    colon after a key (``"parameters"{``) or leaves a trailing comma. None is
    valid JSON, so recalling the call needs a light repair first. It only ever
    runs *after* a strict parse has failed.
    """
    repaired = _MISSING_COLON.sub(r'\1"\2":', text)
    repaired = _BARE_KEY.sub(r'\1"\2"\3', repaired)
    return _TRAILING_COMMA.sub(r"\1", repaired)


def _loads_lenient(text: str) -> Any:
    """Parse JSON, repairing a hand-written tool call if the strict parse fails."""
    try:
        return json.loads(text)
    except ValueError:
        pass
    try:
        return json.loads(_repair_json(text))
    except ValueError:
        return None


def extract_text_tool_calls(content: str) -> list[LLMToolCall]:
    """Recover a tool call a small model wrote as plain JSON in ``content``.

    Local models (llama3.2 in particular) occasionally emit the tool call as the
    assistant's *text* instead of a structured ``tool_calls`` entry. Left alone
    that JSON would be shown to the customer and spoken aloud. When the whole
    content is a tool-call object (or a list of them) we rebuild it; ordinary
    speech - including JSON that is not a tool call - yields an empty list.
    """
    text = content.strip()
    if not text or text[0] not in "{[":
        return []
    parsed = _loads_lenient(text)
    if parsed is None:
        return []
    candidates = parsed if isinstance(parsed, list) else [parsed]
    if not candidates:
        return []
    calls = [call for call in map(_coerce_text_tool_call, candidates) if call]
    # Only ever swallow the content when *everything* is a tool call.
    return calls if len(calls) == len(candidates) else []


class LLMClient(Protocol):
    """Minimal chat-with-tools interface the agent depends on."""

    async def chat(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> LLMResponse: ...

    async def is_available(self) -> tuple[bool, str | None]: ...


class OllamaClient:
    """Ollama ``/api/chat`` client with native tool-call support."""

    def __init__(
        self,
        base_url: str | None = None,
        model: str | None = None,
        *,
        timeout: float | None = None,
        think: bool | None = None,
        temperature: float = 0.2,
    ) -> None:
        self.base_url = (base_url or settings.ollama_base_url).rstrip("/")
        self.model = model or settings.ollama_model
        self.timeout = timeout or settings.ollama_request_timeout_seconds
        self.think = settings.ollama_think if think is None else think
        self.temperature = temperature

    async def chat(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> LLMResponse:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "think": self.think,
            "options": {"temperature": self.temperature},
        }
        if tools:
            payload["tools"] = tools

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(f"{self.base_url}/api/chat", json=payload)
                response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            detail = exc.response.text[:200] if exc.response is not None else ""
            raise LLMUnavailableError(
                f"The local model rejected the request ({exc.response.status_code}). {detail}"
            ) from exc
        except httpx.HTTPError as exc:
            raise LLMUnavailableError(
                f"Could not reach the local model at {self.base_url}. "
                "Is Ollama running?"
            ) from exc

        try:
            data = response.json()
        except ValueError as exc:  # pragma: no cover - defensive
            raise LLMUnavailableError("The local model returned an invalid response.") from exc

        message = data.get("message") or {}
        tool_calls = [
            parsed
            for call in (message.get("tool_calls") or [])
            if (parsed := _parse_tool_call(call)) is not None
        ]
        content = strip_reasoning(message.get("content") or "")

        # A small model sometimes writes the tool call as text: recover it so
        # the raw JSON is executed instead of being shown to the customer.
        if not tool_calls:
            recovered = extract_text_tool_calls(content)
            if recovered:
                return LLMResponse(content="", tool_calls=recovered)

        return LLMResponse(content=content, tool_calls=tool_calls)

    async def stream_chat(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> AsyncIterator[LLMStreamDelta]:
        """Stream a reply token-by-token so callers can start speaking promptly.

        Text arrives as it is generated; tool calls are yielded once the model
        finishes them. Raises :class:`LLMUnavailableError` on transport errors.
        """
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": True,
            "think": self.think,
            "options": {"temperature": self.temperature},
        }
        if tools:
            payload["tools"] = tools

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                async with client.stream(
                    "POST", f"{self.base_url}/api/chat", json=payload
                ) as response:
                    if response.status_code >= 400:
                        await response.aread()
                        raise LLMUnavailableError(
                            f"The local model rejected the request "
                            f"({response.status_code}). {response.text[:200]}"
                        )
                    # Text streams out as it is generated, but a leading "{"
                    # is held back until we can tell an ordinary reply from a
                    # tool call the model wrote as text (see
                    # :func:`extract_text_tool_calls`), so raw JSON is never
                    # spoken or shown to the customer.
                    buffered = ""
                    decided = False
                    async for line in response.aiter_lines():
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            chunk = json.loads(line)
                        except ValueError:
                            continue
                        message = chunk.get("message") or {}
                        content = message.get("content") or ""
                        if content:
                            if decided:
                                yield LLMStreamDelta(content=content)
                            else:
                                buffered += content
                                stripped = buffered.lstrip()
                                if stripped and stripped[0] not in "{[":
                                    decided = True
                                    yield LLMStreamDelta(content=buffered)
                                    buffered = ""
                        for raw in message.get("tool_calls") or []:
                            parsed = _parse_tool_call(raw)
                            if parsed is not None:
                                # A structured tool call settles it: drop any
                                # buffered text and stream normally from here.
                                decided = True
                                buffered = ""
                                yield LLMStreamDelta(tool_call=parsed)
                        if chunk.get("done"):
                            break

                    if not decided and buffered:
                        recovered = extract_text_tool_calls(buffered)
                        if recovered:
                            for call in recovered:
                                yield LLMStreamDelta(tool_call=call)
                        else:
                            yield LLMStreamDelta(content=buffered)
        except httpx.HTTPError as exc:
            raise LLMUnavailableError(
                f"Could not reach the local model at {self.base_url}. "
                "Is Ollama running?"
            ) from exc

    async def is_available(self) -> tuple[bool, str | None]:
        """Return (available, reason). Never raises."""
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                response = await client.get(f"{self.base_url}/api/tags")
                response.raise_for_status()
                data = response.json()
        except httpx.HTTPError as exc:
            return False, f"Local model server unreachable at {self.base_url} ({exc.__class__.__name__})."

        names = {
            (model.get("name") or "").split(":")[0]
            for model in data.get("models", [])
        }
        base_model = self.model.split(":")[0]
        if names and base_model not in names:
            return False, (
                f"Ollama is running but the model '{self.model}' is not pulled. "
                f"Run: ollama pull {self.model}"
            )
        return True, None


def get_llm_client() -> LLMClient:
    """Return the configured local LLM client."""
    return OllamaClient()
