"""Local AI receptionist engine.

The agent runs entirely against a locally hosted Ollama model. There is no paid
or cloud inference anywhere in this package. The model may *choose* tools, but
every business rule and permission check is enforced in Python.
"""

from app.ai.llm import (
    LLMClient,
    LLMResponse,
    LLMToolCall,
    LLMUnavailableError,
    OllamaClient,
    get_llm_client,
)

__all__ = [
    "LLMClient",
    "LLMResponse",
    "LLMToolCall",
    "LLMUnavailableError",
    "OllamaClient",
    "get_llm_client",
]
