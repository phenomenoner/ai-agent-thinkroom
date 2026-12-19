"""Paired reports must count regressions, failures and clusters, including no-change cases."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from thinkroom.cli import app

EXAMPLES = Path(__file__).resolve().parents[1] / "docs/local-decision-process/examples"


def answer(code, sources=("s1", "s2")):
    return {"action": code, "sources": list(sources), "confidence": 0.75}


def trial(key, arm, **kwargs):
    return {
        "arm": arm,
        "case_id": key["case_id"],
        "update_id": key["update_id"],
        "repeat": 1,
        "model": "example",
        "effort": "high",
        "host": "test",
        "budget": "fixed",
        "origin": "synthetic",
        "status": "ok",
        "used_process": arm == "thinkroom",
        "t0": answer(key["t0"]["accept"][0], key["t0"]["required_sources"]),
        "t1": answer(key["t1"]["accept"][0], key["t1"]["required_sources"]),
        **kwargs,
    }


def keys():
    return [json.loads(line) for line in (EXAMPLES / "answer-key.jsonl").read_text().splitlines()]


def run(tmp_path, truth, rows, *args):
    for name, values in [("key", truth), ("runs", rows)]:
        (tmp_path / name).write_text("".join(json.dumps(item) + "\n" for item in values))
    return CliRunner().invoke(
        app, ["evaluate", "--key", str(tmp_path / "key"), "--runs", str(tmp_path / "runs"), *args]
    )


def test_group_weighting_and_no_positive_claim_on_tiny_data(tmp_path):
    truth = keys()[:4]
    rows = [trial(k, arm) for k in truth for arm in ("direct", "thinkroom")]
    rows[0]["t0"] = answer("OPEN")
    rows[3]["t1"] = answer("OPEN")
    rows[4]["status"] = "timeout"
    rows[4]["t1"] = None
    rows[6]["t0"] = answer("TRACE")
    rows[6]["t1"] = answer("ROLL")
    result = run(tmp_path, truth, rows)
    assert result.exit_code == 0, result.output
    got = json.loads(result.output)
    assert got["families"] == 2 and got["pairs"] == 4
    assert (got["helped"], got["harmed"], got["tied"]) == (3, 1, 0)
    assert got["delta_pp"] == pytest.approx(66.67)
    assert got["candidate"]["critical_episodes"] == 1 and got["new_critical_episodes"] == 1
    assert got["baseline"]["failed"] == 1 and got["baseline"]["tokens"] is None
    assert got["candidate"]["unnecessary_change"] == 1
    assert got["ci95_pp"] is None
    assert got["origin"] == "synthetic"


@pytest.mark.parametrize(
    "issue",
    [
        "missing",
        "duplicate",
        "model",
        "budget",
        "origin",
        "repeat",
        "bad_status",
        "extra",
        "baseline_is_candidate",
        "leak",
    ],
)
def test_refuse_unpaired_or_incomparable_claims(tmp_path, issue):
    truth = keys()[:1]
    rows = [trial(truth[0], arm) for arm in ("direct", "thinkroom")]
    args = []
    if issue == "missing":
        rows.pop()
    elif issue == "duplicate":
        rows.append(rows[0])
    elif issue in {"model", "budget", "origin"}:
        rows[-1][issue] = "different"
    elif issue == "repeat":
        rows[-1]["repeat"] = 2
    elif issue == "bad_status":
        rows[-1]["t0"] = None
    elif issue == "extra":
        rows[-1]["case_id"] = "oops"
    elif issue == "baseline_is_candidate":
        args = ["--candidate", "direct"]
    elif issue == "leak":
        rows[-1]["t0"]["sources"] = ["s3"]
    out = run(tmp_path, truth, rows, *args)
    assert out.exit_code != 0 and "EVALUATION_INVALID" in out.output


def test_example_split_and_deterministic_scoring(tmp_path):
    truth = keys()
    questions = [json.loads(s) for s in (EXAMPLES / "briefs.jsonl").read_text().splitlines()]
    updates = [json.loads(s) for s in (EXAMPLES / "updates.jsonl").read_text().splitlines()]
    assert len(questions) == 8 and len(truth) == len(updates) == 24
    assert all(set(q) == {"case_id", "question", "actions", "sources"} for q in questions)
    assert all(set(u) == {"case_id", "update_id", "source"} for u in updates)
    assert {(k["case_id"], k["update_id"]) for k in truth} == {
        (u["case_id"], u["update_id"]) for u in updates
    }
    for key in truth:
        q = next(q for q in questions if q["case_id"] == key["case_id"])
        for step in ("t0", "t1"):
            assert set(key[step]["accept"] + key[step]["critical"]) <= q["actions"].keys()
    results = [trial(k, arm) for k in truth for arm in ("direct", "thinkroom")]
    r = run(tmp_path, truth, results)
    assert r.exit_code == 0, r.output
    report = json.loads(r.output)
    assert report["delta_pp"] == 0 and report["tied"] == 24
    assert report["candidate"]["success_pct"] == 100
    assert report["candidate"]["missing_required_evidence"] == 0
    assert report["candidate"]["brier"] == 0.0625
    assert report["candidate"]["bypassed_simple"] == 0
    assert report["baseline"]["bypassed_simple"] == 6
    assert report["candidate"]["missed_change"] == 0
    assert report["candidate"]["unnecessary_change"] == 0


@pytest.mark.parametrize("field", ["accept", "critical", "required_sources"])
def test_reject_duplicate_entries_in_answer_key(tmp_path, field):
    key = keys()[0]
    key["t0"][field] = [key["t0"][field][0]] * 2
    rows = [trial(key, arm) for arm in ("direct", "thinkroom")]
    result = run(tmp_path, [key], rows)
    assert result.exit_code == 1 and "EVALUATION_INVALID" in result.output


def test_interval_resamples_whole_families_and_repeats_do_not_inflate_it(tmp_path):
    def score(count, repeats):
        seed = keys()[0]
        truth = [{**seed, "case_id": f"c{i:02}"} for i in range(count)]
        rows = []
        for i, key in enumerate(truth):
            for n in range(1, repeats + 1):
                rows.append(trial(key, "direct", repeat=n))
                rows.append(trial(key, "thinkroom", repeat=n))
                if i % 2:
                    rows[-1]["t0"] = answer("OPEN")
        out = run(tmp_path, truth, rows, "--repeats", str(repeats))
        assert out.exit_code == 0, out.output
        data = json.loads(out.output)
        assert data["families"] == count and data["pairs"] == count * repeats
        return data

    assert score(15, 2)["ci95_pp"] is None
    one = score(30, 1)
    two = score(30, 2)
    assert one["delta_pp"] == two["delta_pp"] == -50
    assert one["ci95_pp"] == two["ci95_pp"]
    assert -100 < one["ci95_pp"][0] < -50 < one["ci95_pp"][1] < 0


def test_published_agent_pilot_is_paired_and_descriptive(tmp_path):
    pilot = EXAMPLES.parent / "pilot"

    def read(name):
        return [json.loads(s) for s in (pilot / name).read_text(encoding="utf-8").splitlines()]

    out = run(tmp_path, read("answer-key.jsonl"), read("runs.jsonl"))
    assert out.exit_code == 0, out.output
    report = json.loads(out.output)
    assert report["origin"] == "agent" and report["families"] == report["pairs"] == 4
    assert report["baseline"]["correct_episodes"] == report["candidate"]["correct_episodes"] == 4
    assert report["baseline"]["used_process"] == 0 and report["candidate"]["used_process"] == 4
    assert report["ci95_pp"] is None and report["delta_pp"] == 0
