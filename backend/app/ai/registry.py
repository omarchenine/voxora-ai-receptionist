"""Tool registry: schema exposure and safe dispatch.

Turns the typed tools in :mod:`app.ai.tools` into Ollama function schemas and
executes them so that *no* failure can leak internals to the customer. Internal
detail is preserved in the trace record; the model only ever receives a
customer-safe message.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from fastapi import HTTPException

from app.ai.tools import TOOLS, Tool, ToolContext, ToolError
from app.models.enums import ToolCallStatus

_BY_NAME: dict[str, Tool] = {tool.name: tool for tool in TOOLS}

_GENERIC_ERROR = (
    "I'm sorry, I could not complete that just now. Please try again or ask for a "
    "member of the team."
)


def tool_names() -> list[str]:
    return [tool.name for tool in TOOLS]


def schemas() -> list[dict[str, Any]]:
    """Function-tool schemas in the format Ollama's ``/api/chat`` expects."""
    return [
        {
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description,
                "parameters": tool.parameters,
            },
        }
        for tool in TOOLS
    ]


@dataclass
class ToolOutcome:
    name: str
    arguments: dict[str, Any]
    result: dict[str, Any]
    status: ToolCallStatus = ToolCallStatus.SUCCESS
    error: str | None = None


def execute(
    ctx: ToolContext, name: str, arguments: dict[str, Any] | None
) -> ToolOutcome:
    """Run a tool by name, never raising. Returns a sanitised outcome."""
    args = arguments if isinstance(arguments, dict) else {}
    tool: Tool | None = _BY_NAME.get(name)
    if tool is None:
        return ToolOutcome(
            name=name,
            arguments=args,
            result={"success": False, "error": "That action is not available."},
            status=ToolCallStatus.ERROR,
            error=f"unknown tool: {name}",
        )

    handler: Callable[[ToolContext, dict[str, Any]], dict[str, Any]] = tool.handler
    try:
        result = handler(ctx, args)
    except ToolError as exc:
        return ToolOutcome(
            name=name,
            arguments=args,
            result={"success": False, "error": exc.message},
            status=ToolCallStatus.ERROR,
            error=exc.message,
        )
    except HTTPException as exc:
        message = exc.detail if isinstance(exc.detail, str) else _GENERIC_ERROR
        return ToolOutcome(
            name=name,
            arguments=args,
            result={"success": False, "error": message},
            status=ToolCallStatus.ERROR,
            error=f"HTTP {exc.status_code}: {message}",
        )
    except Exception as exc:  # noqa: BLE001 - deliberately defensive boundary
        return ToolOutcome(
            name=name,
            arguments=args,
            result={"success": False, "error": _GENERIC_ERROR},
            status=ToolCallStatus.ERROR,
            error=f"{exc.__class__.__name__}: {exc}",
        )
    return ToolOutcome(name=name, arguments=args, result=result)
