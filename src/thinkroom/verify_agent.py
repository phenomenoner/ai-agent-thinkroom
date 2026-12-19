"""A reproducible, synthetic two-round example using the public MCP protocol."""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

_BASE = {
    "id": "pilot",
    "text": "Pilot p95 was 1.4 seconds. The run excluded peak traffic.",
    "reference": "sample A",
}
_PEAK = {"id": "peak", "text": "Peak p95 was 6.1 seconds.", "reference": "sample B"}


def _require(value: object, description: str) -> None:
    if not value:
        raise RuntimeError(f"agent verification failed: {description}")


@asynccontextmanager
async def _session(directory: Path) -> AsyncIterator[ClientSession]:
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "thinkroom", "mcp", "--local", str(directory)],
        cwd=directory,
    )
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            yield session


async def _call(client: ClientSession, tool: str, **arguments: Any) -> dict[str, Any]:
    response = await client.call_tool(f"thinkroom_{tool}", arguments)
    data = response.structuredContent
    _require(not response.isError and isinstance(data, dict), tool)
    return dict(data or {})


def _report(source: dict[str, str], *, challenge: bool) -> dict[str, Any]:
    summary = (
        "The pilot alone cannot establish safety at peak."
        if challenge
        else "Latency exceeds the limit at peak."
        if source["id"] == "peak"
        else "The pilot meets the target under normal load."
    )
    return {
        "summary": summary,
        "findings": [
            {
                "claim": "The pilot covered peak traffic." if challenge else summary,
                "evidence": source["text"],
                "source_id": source["id"],
                "relationship": "contradicts" if challenge else "supports",
            }
        ],
        "assumption": "The target is p95 below two seconds.",
        "uncertainty": "The sample may not represent every workload.",
        "falsifier": "A repeatable peak-load result below two seconds.",
        "next_check": "Repeat at the expected concurrent user count.",
    }


async def _finish(client: ClientSession, job: str, *, second: bool) -> dict[str, Any]:
    await _call(
        client, "submit_branch", job_id=job, branch_id="b2", report=_report(_BASE, challenge=True)
    )
    first = await _call(
        client, "inspect", job_id=job, section="evidence", branch_id="b1", evidence_id="e1"
    )
    _require(first["items"][0]["citation"]["match"] == "exact", "exact source excerpt")
    await _call(
        client,
        "critique",
        job_id=job,
        review={
            "agreements": ["The pilot alone is insufficient."],
            "contradictions": [
                "Peak results conflict with a pilot-only projection."
                if second
                else "Peak results are missing."
            ],
            "unsupported_claims": ["All workloads behave alike."],
            "blind_spots": ["Run-to-run variance."],
            "discriminating_evidence": ["Repeat the peak test."],
            "branch_assessments": [
                {
                    "branch_id": b,
                    "strengths": ["Cites a measurement."],
                    "weaknesses": ["One sample."],
                    "support_level": "mixed",
                }
                for b in ("b1", "b2")
            ],
        },
    )
    return await _call(
        client,
        "decide",
        job_id=job,
        proposal={
            "disposition": "REJECT_ALL" if second else "NEED_MORE_EVIDENCE",
            "recommendation": "Defer expansion and fix peak latency."
            if second
            else "Measure peak latency first.",
            "rationale": "Peak latency is above the limit."
            if second
            else "Only pilot results are available.",
            "ranked_alternatives": [
                {
                    "title": "Limited access",
                    "description": "Keep the pilot.",
                    "tradeoffs": ["Narrower access."],
                }
            ],
            "disagreements": ["How much traffic the pilot represents."],
            "uncertainties": ["Peak variance."],
            "falsifiers": ["A repeatable peak pass."],
            "next_actions": ["Repeat the peak test."],
            "choice": "fix" if second else "measure",
            "updates": [
                {"source_id": "peak", "effect": "used", "reason": "Peak latency exceeds the limit."}
            ]
            if second
            else [],
            "basis": [{"branch_id": b, "evidence_id": "e1"} for b in ("b1", "b2")],
        },
    )


async def _verify(directory: Path) -> dict[str, Any]:
    async with _session(directory) as client:
        caps = await _call(client, "capabilities")
        _require(caps["mode"] == "local" and not caps["provider_requests"], "local mode")
        room = await _call(
            client,
            "research",
            question="Can we open bulk import to all users with a two-second p95 target?",
            frame={
                "options": ["open", "fix", "measure"],
                "uncertain_option": "measure",
                "decision_rule": "Only open if p95 stays below two seconds at peak.",
                "test": "Replay production peak traffic.",
                "authorship": "single_agent",
                "hypotheses": [
                    {"claim": "Load scales", "prediction": "Peak p95 stays below two seconds."},
                    {"claim": "Saturation", "prediction": "Peak p95 reaches two seconds or more."},
                ],
            },
            sources=[_BASE],
            idempotency_key="pilot",
        )
        job = room["job_id"]
        await _call(
            client,
            "submit_branch",
            job_id=job,
            branch_id="b1",
            report=_report(_BASE, challenge=False),
        )
        hidden = await client.call_tool("thinkroom_inspect", {"job_id": job, "section": "evidence"})
        _require(hidden.isError and "SEALED" in str(hidden.content), "sealed branches")
    async with _session(directory) as client:
        checkpoint = await _call(client, "brief", job_id=job)
        _require(checkpoint["pending"] == ["b2"], "restart readback")
        before = await _finish(client, job, second=False)
        follow = await _call(client, "revisit", job_id=job, sources=[_PEAK], idempotency_key="peak")
        child = follow["job_id"]
        _require(
            child != job and follow["parent_job_id"] == job and not follow["decision"], "lineage"
        )
        await _call(
            client,
            "submit_branch",
            job_id=child,
            branch_id="b1",
            report=_report(_PEAK, challenge=False),
        )
        after = await _finish(client, child, second=True)
        _require(before == await _call(client, "brief", job_id=job), "original decision")
        _require(
            after["changes"]["disposition_changed"]
            and after["changes"]["new_source_ids_in_basis"] == ["peak"]
            and after["process"]["choice_changed"]
            and after["decision"]["choice"] == "fix"
            and after["evidence"]["verified"] == 0,
            "evidence and verification",
        )
        return {
            "status": "ok",
            "inputs": "synthetic",
            "mcp_restart_readback": True,
            "provider_calls": 0,
            "verified": after["evidence"]["verified"],
            "choice_changed": after["process"]["choice_changed"],
            "initial": before["decision"]["disposition"],
            "revised": after["decision"]["disposition"],
            "disposition_changed": after["changes"]["disposition_changed"],
            "new_source_ids_in_basis": after["changes"]["new_source_ids_in_basis"],
            "brief_utf8_bytes": len(
                json.dumps(after, ensure_ascii=False, separators=(",", ":")).encode()
            ),
        }


def verify_agent() -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="thinkroom-agent-verification-") as root:
        return asyncio.run(asyncio.wait_for(_verify(Path(root)), timeout=60))
