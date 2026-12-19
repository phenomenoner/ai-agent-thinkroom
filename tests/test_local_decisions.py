"""The local research protocol distinguishes changing a choice from rewriting an answer."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from thinkroom.agent_tools import catalog
from thinkroom.cli import app
from thinkroom.local import LocalResearch
from thinkroom.mcp import invoke_tool
from thinkroom.rooms import RoomError

FRAME = {
    "options": ["OPEN", "FIX", "MEASURE"],
    "uncertain_option": "MEASURE",
    "decision_rule": "Open only if the peak p95 is under 2 seconds.",
    "test": "Replay at peak load.",
    "authorship": "single_agent",
    "hypotheses": [
        {"claim": "Load is stable", "prediction": "Peak p95 below the target."},
        {"claim": "Queue saturates", "prediction": "Peak p95 above the target."},
    ],
}
START = {
    "question": "Can we release the import queue?",
    "sources": [{"id": "pilot", "text": "Off peak: 1.4 s.", "reference": "test R1"}],
    "frame": FRAME,
    "idempotency_key": "one",
}
RIVAL = {"branch_id": "b2", "evidence_id": "e1"}
FIRST = {"branch_id": "b1", "evidence_id": "e1"}


def call(root, name, **kwargs):
    return invoke_tool(catalog(LocalResearch(root)), "thinkroom_" + name, kwargs, local=True)


def collect(root, job, *, both=True, linked=True, new=False, conflict=True):
    for index in (1, 2):
        source = "peak" if new and index == 2 else "pilot"
        finding = {
            "claim": "The pilot represents all traffic.",
            "evidence": "Peak: 6.1 s." if source == "peak" else "Off peak: 1.4 s.",
            "relationship": "contradicts" if conflict and index == 2 else "supports",
        }
        if linked:
            finding["source_id"] = source
        report = {
            "summary": "Test result",
            "assumption": "Similar load",
            "uncertainty": "Future traffic",
            "falsifier": "Slower at peak",
            "next_check": "Obtain peak data",
            "findings": [finding],
        }
        if not both and index == 2:
            report = {"error": "missing run"}
        result = call(root, "submit_branch", job_id=job, branch_id=f"b{index}", report=report)
        if index == 1:
            assert result["sealed"] and result["evidence"] is None
            assert "counterevidence" not in result["process"]
    return call(
        root,
        "critique",
        job_id=job,
        review={
            "agreements": [],
            "contradictions": [],
            "unsupported_claims": [],
            "blind_spots": [],
            "discriminating_evidence": ["Observe the peak distribution"],
            "branch_assessments": [
                {
                    "branch_id": b,
                    "strengths": ["Direct quote"],
                    "weaknesses": [],
                    "support_level": "mixed",
                }
                for b in result["succeeded"]
            ],
        },
    )


def choose(root, job, choice="MEASURE", **changes):
    proposal = {
        "choice": choice,
        "disposition": "NEED_MORE_EVIDENCE" if choice == "MEASURE" else "RECOMMEND",
        "recommendation": "Use the observed threshold.",
        "rationale": "The peak distribution determines this decision.",
        "ranked_alternatives": [
            {"title": "Wait", "description": "Re-test", "tradeoffs": ["Delay"]}
        ],
        "disagreements": [],
        "uncertainties": ["Future traffic"],
        "falsifiers": ["New peak data"],
        "next_actions": ["Repeat the peak test"],
        "basis": [FIRST, RIVAL],
        **changes,
    }
    return call(root, "decide", job_id=job, proposal=proposal)


def test_shipping_entrypoint_is_local_even_if_service_settings_are_present(tmp_path, monkeypatch):
    monkeypatch.setenv("THINKROOM_ENDPOINT", "http://127.0.0.1:1")
    result = CliRunner().invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "serve " not in result.output and "research " not in result.output
    assert "evaluate" in result.output
    check = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys,thinkroom.cli,thinkroom.mcp,thinkroom.local; "
            "print([n for n in sys.modules if n in ['thinkroom.service','thinkroom.sdk','thinkroom.api','thinkroom.backends']])",
        ],
        text=True,
        capture_output=True,
        check=True,
    )
    assert check.stdout.strip() == "[]"
    assert call(tmp_path, "capabilities")["local_only"] is True


def test_predictions_are_separate_and_the_rule_is_bound(tmp_path):
    from mcp.server.fastmcp.exceptions import ToolError

    opened = call(tmp_path, "research", **START)
    assert opened["branch_count"] == 2
    assert opened["process"]["authorship"] == "single_agent"
    view = call(tmp_path, "inspect", job_id=opened["job_id"], section="assignment", branch_id="b1")
    text = json.dumps(view)
    assert FRAME["decision_rule"] in text and FRAME["test"] in text
    assert FRAME["hypotheses"][0]["prediction"] in text
    assert FRAME["hypotheses"][1]["claim"] not in text
    assert FRAME["hypotheses"][1]["prediction"] not in text
    assert call(tmp_path, "research", **START)["job_id"] == opened["job_id"]
    with pytest.raises(ToolError, match="IDEMPOTENCY_CONFLICT"):
        call(tmp_path, "research", **{**START, "frame": {**FRAME, "decision_rule": "Changed"}})
    for change in [
        {"options": ["a", " A "]},
        {"uncertain_option": "bogus"},
        {"hypotheses": [FRAME["hypotheses"][0]] * 2},
    ]:
        with pytest.raises(ToolError, match="INVALID_ARGUMENT"):
            call(tmp_path, "research", **{**START, "frame": {**FRAME, **change}})


def test_counterevidence_cannot_be_omitted_and_revisit_records_update(tmp_path):
    from mcp.server.fastmcp.exceptions import ToolError

    job = call(tmp_path, "research", **START)["job_id"]
    ready = collect(tmp_path, job)
    assert ready["process"]["counterevidence"] == [RIVAL]
    with pytest.raises(ToolError, match="MISSING_COUNTEREVIDENCE"):
        choose(tmp_path, job, basis=[FIRST])
    with pytest.raises(ToolError, match="INVALID_CHOICE"):
        choose(tmp_path, job, choice="UNKNOWN")
    with pytest.raises(ToolError, match="INVALID_CHOICE"):
        choose(tmp_path, job, disposition="RECOMMEND")
    dismissed = [{**RIVAL, "reason": "Same pilot, no peak sample"}]
    with pytest.raises(ToolError, match="INVALID_DISMISSAL"):
        choose(tmp_path, job, dismissed=dismissed)
    result = choose(tmp_path, job, basis=[FIRST], dismissed=dismissed)
    assert result["decision"]["choice"] == "MEASURE"
    assert result["evidence"]["verified"] == 0
    assert choose(tmp_path, job, basis=[FIRST], dismissed=dismissed) == result
    child = call(tmp_path, "revisit", job_id=job, sources=[{"id": "peak", "text": "Peak: 6.1 s."}])[
        "job_id"
    ]
    assert call(tmp_path, "brief", job_id=child)["decision"] is None
    with pytest.raises(RoomError, match="SEALED"):
        LocalResearch(tmp_path).inspect(child, section="changes")
    collect(tmp_path, child, new=True)
    with pytest.raises(ToolError, match="UPDATE_COVERAGE"):
        choose(tmp_path, child, choice="FIX")
    with pytest.raises(ToolError, match="UPDATE_MISMATCH"):
        choose(
            tmp_path,
            child,
            choice="FIX",
            updates=[{"source_id": "peak", "effect": "irrelevant", "reason": "n/a"}],
        )
    answer = choose(
        tmp_path,
        child,
        choice="FIX",
        updates=[
            {"source_id": "peak", "effect": "used", "reason": "The release threshold is exceeded."}
        ],
    )
    assert answer["decision"]["choice"] == "FIX"
    assert answer["process"]["choice_changed"] is True
    assert call(tmp_path, "brief", job_id=job) == result
    assert "The release threshold" in json.dumps(
        call(tmp_path, "inspect", job_id=child, section="decision")
    )


def test_incomplete_or_unlinked_evidence_only_allows_a_request_for_more(tmp_path):
    from mcp.server.fastmcp.exceptions import ToolError

    for both, linked in [(False, True), (True, False)]:
        root = tmp_path / str(both)
        job = call(root, "research", **START)["job_id"]
        collect(root, job, both=both, linked=linked, conflict=False)
        with pytest.raises(ToolError, match="INSUFFICIENT_BASIS"):
            choose(root, job, choice="OPEN", basis=[FIRST])
        assert choose(root, job, basis=[FIRST])["decision"]["choice"] == "MEASURE"


def test_duplicate_source_and_new_wording_do_not_imply_a_changed_choice(tmp_path):
    parent = call(tmp_path, "research", **START)["job_id"]
    collect(tmp_path, parent)
    original = choose(tmp_path, parent)
    duplicate = {**START["sources"][0], "id": "other"}
    child = call(tmp_path, "revisit", job_id=parent, sources=[duplicate])["job_id"]
    review = collect(tmp_path, child)
    assert review["process"]["overlap"] == [
        {"same": k, "source_ids": ["pilot", "other"]} for k in ("text", "reference")
    ]
    update = {"source_id": "other", "effect": "duplicate", "reason": "Reprint of the pilot."}
    revised = choose(tmp_path, child, recommendation="Still wait for peak data.", updates=[update])
    assert revised["process"]["choice_changed"] is False
    changes = call(tmp_path, "inspect", job_id=child, section="changes")["items"]
    assert changes[0]["before_choice"] == changes[0]["after_choice"] == "MEASURE"
    assert changes[0]["choice_changed"] is False and changes[1] == {
        "kind": "source_impact",
        **update,
    }
    assert call(tmp_path, "brief", job_id=parent) == original


def test_published_agent_workflow_runs_end_to_end(tmp_path):
    guide = Path(__file__).resolve().parents[1] / "docs/agent-workflows.md"
    examples = re.findall(r"```json\n(.*?)\n```", guide.read_text(encoding="utf-8"), re.DOTALL)
    job = call(tmp_path, "research", **json.loads(examples[0]))["job_id"]
    operations = ["submit_branch", "submit_branch", "critique", "decide", "revisit"]
    outputs = [
        call(tmp_path, op, **json.loads(body.replace('"JOB"', json.dumps(job))))
        for op, body in zip(operations, examples[1:], strict=True)
    ]
    assert outputs[-2]["decision"]["choice"] == "measure"
    assert outputs[-1]["parent_job_id"] == job
    assert outputs[-1]["process"]["added_source_ids"] == ["peak"]
