"""Source-only compatibility tests for the retired provider transport."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from typing import Any

from pydantic import Field, StrictInt, ValidationError

from .agent_tools import AgentTool, Count, Job, ListJobs, Page, Reassess, SharedInputs
from .mcp import serve_catalog
from .rooms import RoomError
from .schemas import StrictModel
from .sdk import ThinkroomClient, ThinkroomError

_SAFE_REMOTE_ERRORS: dict[str, tuple[str, str, dict[str, str]]] = {
    "SEALED": ("SEALED", "branch results are not yet available", {}),
    "WRONG_PHASE": ("WRONG_PHASE", "revisit requires a finished decision", {}),
    "DUPLICATE_SOURCE": ("DUPLICATE_SOURCE", "use a new source ID", {}),
    "CONTEXT_LIMIT": ("CONTEXT_LIMIT", "combined context is too large", {}),
    "SOURCE_NOT_FOUND": ("SOURCE_NOT_FOUND", "unknown source ID", {}),
    "BRANCH_NOT_FOUND": ("BRANCH_NOT_FOUND", "unknown branch ID", {}),
    "PAYLOAD_TOO_LARGE": (
        "INVALID_ARGUMENT",
        "request exceeds configured limit",
        {"service_code": "PAYLOAD_TOO_LARGE"},
    ),
    "INVALID_ARGUMENT": ("INVALID_ARGUMENT", "request is invalid", {}),
    "INVALID_REQUEST": ("INVALID_ARGUMENT", "request is invalid", {}),
    "INVALID_IDEMPOTENCY_KEY": ("INVALID_ARGUMENT", "request is invalid", {}),
    "INVALID_CURSOR": ("INVALID_ARGUMENT", "request is invalid", {}),
    "INVALID_HOST": ("INVALID_ARGUMENT", "request is invalid", {}),
    "METHOD_NOT_ALLOWED": ("INVALID_ARGUMENT", "method is not allowed", {}),
    "NOT_FOUND": ("NOT_FOUND", "Thinkroom resource not found", {}),
    "IDEMPOTENCY_CONFLICT": ("CONFLICT", "Thinkroom request conflicts", {}),
    "RESOURCE_EXHAUSTED": ("RESOURCE_EXHAUSTED", "Thinkroom capacity exhausted", {}),
    "NOT_READY": ("UNAVAILABLE", "Thinkroom service unavailable", {}),
    "INTERNAL_ERROR": ("INTERNAL_ERROR", "Thinkroom tool failed", {}),
    "TRANSPORT_ERROR": ("UNAVAILABLE", "Thinkroom service unavailable", {}),
}


def _mcp_call(operation: Callable[[], Any]) -> Any:
    error: BaseException
    try:
        return operation()
    except ValidationError as exc:
        from mcp.server.fastmcp.exceptions import ToolError

        fields = exc.errors(include_url=False, include_input=False, include_context=False)
        details: dict[str, Any] = {
            "errors": [
                {"type": f["type"], "loc": list(f["loc"]) if f["type"] != "extra_forbidden" else []}
                for f in fields[:8]
            ]
        }
        if any(f["type"] in {"string_too_long", "bytes_too_long"} for f in fields):
            details["service_code"] = "PAYLOAD_TOO_LARGE"
        error = ToolError(
            json.dumps(
                {
                    "code": "INVALID_ARGUMENT",
                    "message": "input validation failed",
                    "details": details,
                }
            )
        )
    except ThinkroomError as exc:
        from mcp.server.fastmcp.exceptions import ToolError

        code, message, details = _SAFE_REMOTE_ERRORS.get(
            exc.code,
            ("INTERNAL_ERROR", "Thinkroom tool failed", {}),
        )
        error = ToolError(json.dumps({"code": code, "message": message, "details": details}))
    except Exception:
        from mcp.server.fastmcp.exceptions import ToolError

        error = ToolError(
            json.dumps(
                {
                    "code": "INTERNAL_ERROR",
                    "message": "Thinkroom tool failed",
                    "details": {},
                }
            )
        )
    raise error from None


def thinkroom_research(
    question: str,
    context: str | None = None,
    domain: str = "generic",
    branch_count: int = 3,
    idempotency_key: str | None = None,
    sources: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Python compatibility wrapper. MCP schemas are defined by the command catalog."""
    extra = {"sources": sources} if sources else {}
    return _mcp_call(
        lambda: ThinkroomClient().research(
            question,
            context=context,
            domain=domain,
            branch_count=branch_count,
            **extra,
            idempotency_key=idempotency_key,
        )
    )


def thinkroom_get_research(job_id: str) -> dict[str, Any]:
    return _mcp_call(lambda: ThinkroomClient().get(job_id))


def thinkroom_list_research(limit: int = 20, cursor: str | None = None) -> dict[str, Any]:
    return _mcp_call(lambda: ThinkroomClient().list(limit=limit, cursor=cursor))


def thinkroom_cancel_research(job_id: str) -> dict[str, Any]:
    return _mcp_call(lambda: ThinkroomClient().cancel(job_id))


def invoke_tool(
    tools: dict[str, AgentTool], name: str, arguments: dict[str, Any], *, local: bool
) -> dict[str, Any]:
    def invoke() -> dict[str, Any]:
        if name not in tools:
            raise RoomError("UNKNOWN_TOOL")
        return tools[name].invoke(arguments, local=local)

    return _mcp_call(invoke)


class Start(SharedInputs):
    branch_count: Count = 3


class Wait(Job):
    wait_seconds: StrictInt = Field(default=0, ge=0, le=20)


def run_stdio() -> None:
    client = ThinkroomClient()
    tools = {
        "thinkroom_capabilities": AgentTool(
            "Service readiness.", StrictModel, client.capabilities, read_only=True
        ),
        "thinkroom_research": AgentTool(
            "Submit a service job.", Start, client.research, creates=True
        ),
        "thinkroom_get_research": AgentTool(
            "Get service research.", Job, client.get, read_only=True
        ),
        "thinkroom_brief": AgentTool("Read status.", Wait, client.brief, read_only=True),
        "thinkroom_inspect": AgentTool("Read one page.", Page, client.inspect, read_only=True),
        "thinkroom_revisit": AgentTool("Reassess a job.", Reassess, client.revisit, creates=True),
        "thinkroom_list_research": AgentTool(
            "List service jobs.", ListJobs, client.list, read_only=True
        ),
        "thinkroom_cancel_research": AgentTool(
            "Cancel a service job.", Job, client.cancel, destructive=True
        ),
    }
    asyncio.run(
        serve_catalog(tools, invoke_tool, "Legacy service regression transport. ", local=False)
    )
