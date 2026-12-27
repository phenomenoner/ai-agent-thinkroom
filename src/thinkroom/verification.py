"""Check the installed local bundle and launch a real default stdio process."""

from __future__ import annotations

import asyncio
import sys
import tempfile
from pathlib import Path
from typing import Any

from . import __version__
from .skills import _manifest


def verify_package() -> dict[str, Any]:
    expected = {
        "thinkroom-compare-options-and-test-hypotheses/SKILL.md",
        "thinkroom-compare-options-and-test-hypotheses/agents/openai.yaml",
        "thinkroom-install/SKILL.md",
        "thinkroom-install/agents/openai.yaml",
        "thinkroom-operate/SKILL.md",
        "thinkroom-operate/agents/openai.yaml",
        "thinkroom-trigger/SKILL.md",
        "thinkroom-trigger/agents/openai.yaml",
    }
    manifest, _, payloads = _manifest()
    declared = {entry["path"] for entry in manifest["entries"]}
    if declared != expected or set(payloads) != expected:
        raise RuntimeError("package verification: bundled Skills payload set mismatch")
    for relative in expected:
        if relative.endswith("/agents/openai.yaml") and b"interface:" not in payloads[relative]:
            raise RuntimeError(f"package verification: invalid Codex metadata: {relative}")
    if manifest["product_version"] != __version__:
        raise RuntimeError("package verification: Skills version does not match the package")
    return {"status": "ok", "version": __version__, "managed_payloads": len(expected)}


async def _process(home: Path) -> dict[str, Any]:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    from .agent_tools import catalog

    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "thinkroom", "mcp"],
        cwd=home,
        env={
            "HOME": str(home),
            "USERPROFILE": str(home),
            "THINKROOM_BACKEND": "invalid",
            "THINKROOM_ENDPOINT": "http://127.0.0.1:1",
        },
    )
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            tools = (await session.list_tools()).tools
            if {t.name for t in tools} != set(catalog()) or any(
                not t.annotations or t.annotations.openWorldHint is not False for t in tools
            ):
                raise RuntimeError("unexpected local tool inventory")
            result = await session.call_tool("thinkroom_capabilities", {})
            info = result.structuredContent or {}
            if (
                result.isError
                or info.get("version") != __version__
                or info.get("mode") != "local"
                or info.get("provider_requests") is not False
                or info.get("ready") is not True
                or info.get("decision_frame") is not True
            ):
                raise RuntimeError("default stdio process is not local and ready")
            initial = await session.call_tool("thinkroom_list_research", {})
            if initial.isError or (initial.structuredContent or {}).get("items") != []:
                raise RuntimeError("unexpected records in temporary home")
    return {
        "status": "ok",
        "transport": "stdio",
        "mode": "local",
        "version": __version__,
        "tools": len(tools),
    }


def verify_process() -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="thinkroom-stdio-") as root:
        return asyncio.run(asyncio.wait_for(_process(Path(root)), timeout=45))
