"""Local agent workflow, including facts that must stay hidden until comparison."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256

import pytest
from pydantic import ValidationError

from thinkroom.local import LocalResearch
from thinkroom.rooms import BranchReport, Critique, Decision, Failure, RoomError
from thinkroom.schemas import Source

QUESTION = "Should we replace the import queue this quarter?"
TEXT = "測試 📦\nThe queue drained in 40 seconds.\nOnly two retries."
QUOTE = "The queue drained in 40 seconds."
SOURCE = {"id": "run", "text": TEXT, "reference": "bench #18"}
LENSES = ["Keep the existing worker", "Rebuild the pipeline"]


def study(root, **overrides):
    client = LocalResearch(root)
    opts = dict(question=QUESTION, sources=[Source(**SOURCE)], lenses=LENSES)
    result = client.research(**{**opts, **overrides})
    assert result["state"] == "rolling_out"
    assert result["mode"] == "local"
    return client, result["job_id"]


def report(claim="No rewrite needed", **changes):
    return BranchReport.model_validate(
        {
            "summary": claim,
            "findings": [
                {
                    "claim": claim,
                    "evidence": QUOTE,
                    "relationship": "supports",
                    "source_id": "run",
                },
                {"claim": claim, "relationship": "contradicts", "evidence": "small data set"},
            ],
            "assumption": "Peak load is comparable",
            "uncertainty": "Tail latency unknown",
            "falsifier": "A backlog during the next peak",
            "next_check": "Replay peak traffic",
            **changes,
        }
    )


def review(ids=("b1", "b2")):
    return Critique(
        agreements=["The sample is small"],
        contradictions=["Whether the queue is stable"],
        unsupported_claims=["Peak behavior"],
        blind_spots=["Time to roll back"],
        discriminating_evidence=["Run a replay with the real arrival distribution"],
        branch_assessments=[
            dict(
                branch_id=bid,
                strengths=["Concrete test"],
                weaknesses=["Scope"],
                support_level="mixed",
            )
            for bid in ids
        ],
    )


def decision(disposition="NEED_MORE_EVIDENCE", bid="b1", **changes):
    return Decision.model_validate(
        {
            "disposition": disposition,
            "recommendation": "Keep the queue while testing at peak.",
            "rationale": "No peak test yet.",
            "ranked_alternatives": [
                {"title": "Replace", "description": "Split queue", "tradeoffs": ["Migration risk"]}
            ],
            "disagreements": ["Risk of waiting"],
            "uncertainties": ["Peak throughput"],
            "falsifiers": ["A peak backlog"],
            "next_actions": ["Run the load test"],
            "basis": [{"branch_id": bid, "evidence_id": "e1"}],
            **changes,
        }
    )


def finish(client, job, disposition="NEED_MORE_EVIDENCE"):
    client.branch(job, "b1", report())
    client.branch(job, "b2", report("Replace next quarter"))
    client.critique(job, review())
    return client.decide(job, decision(disposition))


def test_assignments_seal_results_until_all_branches_are_accounted_for(tmp_path):
    client, job = study(tmp_path, context="shared facts")
    view = client.inspect(job, section="assignment", branch_id="b2")
    assert "shared facts" in json.dumps(view)
    assert LENSES[1] in json.dumps(view)
    assert LENSES[0] not in json.dumps(view)
    with pytest.raises(RoomError, match="BRANCH_NOT_FOUND"):
        client.branch(job, "b7", report())
    client.branch(job, "b1", report("PRIVATE OPINION"))
    resumed = LocalResearch(tmp_path)
    for data in (
        resumed.inspect(job, section="assignment", branch_id="b2"),
        resumed.inspect(job, section="sources"),
        resumed.list(),
        resumed.brief(job),
    ):
        assert "PRIVATE OPINION" not in json.dumps(data)
    for section in ("claims", "evidence", "branches", "checks", "decision", "critique", "changes"):
        with pytest.raises(RoomError, match="SEALED"):
            resumed.inspect(job, section=section)
    with pytest.raises(RoomError, match="WRONG_PHASE"):
        resumed.critique(job, review())
    assert resumed.brief(job)["pending"] == ["b2"]
    resumed.branch(job, "b2", report("Choose replacement"))
    assert "PRIVATE OPINION" in json.dumps(resumed.inspect(job, section="claims"))
    assert resumed.brief(job)["state"] == "critiquing"
    with pytest.raises(RoomError, match="WRONG_PHASE"):
        resumed.decide(job, decision())
    with pytest.raises(RoomError, match="COVERAGE"):
        resumed.critique(job, review(["b1"]))
    resumed.critique(job, review())
    with pytest.raises(RoomError, match="UNKNOWN_EVIDENCE"):
        resumed.decide(job, decision(bid="b9"))
    result = resumed.decide(job, decision())
    assert result["state"] == "succeeded"
    assert result["evidence"]["total"] == 4
    assert result["evidence"]["verified"] == 0
    assert result["evidence"]["exact"] == 2
    assert result["evidence"]["contradicts"] == 2
    assert result["evidence"]["shared_sources"] == ["run"]
    assert result["decision"]["disagreements"] == ["Risk of waiting"]
    assert result["decision"]["uncertainties"] == ["Peak throughput"]
    assert result["checks"][0] == review().discriminating_evidence[0]
    assert result["authorship"] == "caller_supplied"
    assert result["pending"] == []
    item = resumed.inspect(job, section="evidence", branch_id="b1", limit=1)
    assert item["total"] == 2 and item["next_offset"] == 1
    row = item["items"][0]
    assert row["verification_status"] == "unverified"
    assert row["citation"] == {
        "match": "exact",
        "source_id": "run",
        "reference": "bench #18",
        "sha256": sha256(TEXT.encode()).hexdigest(),
        "start": TEXT.index(QUOTE),
        "end": TEXT.index(QUOTE) + len(QUOTE),
    }
    assert row["evidence_id"] == "e1"
    assert row["claims"] == [1]
    assert "small data set" in json.dumps(
        resumed.inspect(job, section="evidence", relationship="contradicts")
    )
    assert "Peak behavior" in json.dumps(resumed.inspect(job, section="critique"))
    assert "e1" in json.dumps(resumed.inspect(job, section="decision"))
    assert resumed.cancel(job)["state"] == "succeeded"


def test_replay_is_exact_and_conflicting_writes_cannot_overwrite(tmp_path):
    room, job = study(tmp_path, idempotency_key="same")
    again = room.research(
        QUESTION, lenses=LENSES, sources=[Source(**SOURCE)], idempotency_key="same"
    )
    assert again["job_id"] == job
    with pytest.raises(RoomError, match="IDEMPOTENCY_CONFLICT"):
        room.research(QUESTION + " now", lenses=LENSES, idempotency_key="same")
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(lambda _: LocalResearch(tmp_path).branch(job, "b1", report()), range(2))
        )
    assert all(r["pending"] == ["b2"] for r in results)
    with pytest.raises(RoomError, match="CONFLICT"):
        room.branch(job, "b1", report("Replace now"))
    room.branch(job, "b2", report("New"))
    room.critique(job, review())
    room.critique(job, review())
    final = room.decide(job, decision())
    assert room.decide(job, decision()) == final
    assert room.branch(job, "b1", report())["state"] == "succeeded"
    with pytest.raises(RoomError, match="CONFLICT"):
        room.decide(job, decision("REJECT_ALL"))
    assert LocalResearch(tmp_path).brief(job) == final


def test_cancel_and_failures_do_not_create_false_success(tmp_path):
    client, job = study(tmp_path)
    client.branch(job, "b1", report())
    assert client.cancel(job)["state"] == "cancelled"
    with pytest.raises(RoomError, match="WRONG_PHASE"):
        client.branch(job, "b2", report())
    with pytest.raises(RoomError, match="SEALED"):
        client.inspect(job, section="evidence")
    _, job = study(tmp_path)
    failed = Failure(error="Missing data")
    client.branch(job, "b1", failed)
    result = client.branch(job, "b2", failed)
    assert result["state"] == "failed"
    assert result["error_code"] == "NO_SUCCESSFUL_BRANCHES"
    assert result["decision"] is None
    _, job = study(tmp_path)
    client.branch(job, "b1", report())
    client.branch(job, "b2", failed)
    client.critique(job, review(["b1"]))
    result = client.decide(job, decision())
    assert result["completion_status"] == "partial"
    assert result["failed"] == ["b2"] and result["decision"]


def test_revisit_is_a_new_sealed_question_with_prior_evidence_but_no_answers(tmp_path):
    room, job = study(tmp_path)
    new = [Source(id="peak", text="Peak experiment took 93s")]
    with pytest.raises(RoomError, match="WRONG_PHASE"):
        room.revisit(job, new)
    original = finish(room, job)
    revised = room.revisit(job, new, idempotency_key="follow")
    other = revised["job_id"]
    assert job != other and revised["parent_job_id"] == job
    assert revised["decision"] is None
    assert revised["pending"] == ["b1", "b2"]
    assignment = json.dumps(room.inspect(other, section="assignment", branch_id="b1"))
    assert (
        "Keep the queue while testing" not in assignment and "No rewrite needed" not in assignment
    )
    assert "bench #18" in assignment and "peak" in assignment
    finish(room, other, "RECOMMEND")
    changes = room.brief(other)["changes"]
    assert changes["disposition_changed"] is True
    assert changes["added_source_ids"] == ["peak"]
    assert changes["uncited_new_source_ids"] == ["peak"]
    assert changes["previous_disposition"] == "NEED_MORE_EVIDENCE"
    assert room.brief(job) == original
    assert room.revisit(job, new, idempotency_key="follow")["job_id"] == other
    assert len(room.list()["items"]) == 2
    with pytest.raises(RoomError, match="DUPLICATE_SOURCE"):
        room.revisit(job, [Source(**SOURCE)])


def test_quote_and_input_boundaries(tmp_path):
    client, job = study(tmp_path)
    with pytest.raises(RoomError, match="CITATION_MISMATCH"):
        client.branch(
            job,
            "b1",
            report(
                findings=[
                    dict(
                        claim="Unsupported",
                        evidence="42 seconds",
                        relationship="supports",
                        source_id="run",
                    )
                ]
            ),
        )
    with pytest.raises(ValidationError):
        report(
            findings=[
                dict(
                    claim="Oops",
                    evidence=QUOTE,
                    relationship="supports",
                    verification_status="verified",
                )
            ]
        )
    assert client.brief(job)["pending"] == ["b1", "b2"]
    with pytest.raises(RoomError, match="DUPLICATE_LENS"):
        study(tmp_path, lenses=["Repeat", "  repeat  "])
    with pytest.raises(RoomError, match="NOT_FOUND"):
        client.brief("missing")
    with pytest.raises(RoomError, match="INVALID_ARGUMENT"):
        client.inspect(job, section="sources", limit=0)
    with pytest.raises((RoomError, ValidationError)):
        study(tmp_path, sources=[Source(**SOURCE)] * 2)
    with pytest.raises((RoomError, ValidationError)):
        study(tmp_path, context="x" * 100000)
    assert "No rewrite" not in json.dumps(client.list())


def test_drill_down_to_one_citation_and_distinguish_new_excerpts_from_cited_ones(tmp_path):
    client, job = study(tmp_path)
    finish(client, job)
    with pytest.raises(RoomError, match="INVALID_ARGUMENT"):
        client.inspect(job, section="evidence", evidence_id="e1")
    row = client.inspect(job, section="evidence", branch_id="b2", evidence_id="e2")
    assert row["total"] == 1 and row["items"][0]["relationship"] == "contradicts"
    child = client.revisit(job, [Source(id="spike", text="Peak time was 96 s.")])["job_id"]
    client.branch(
        child,
        "b1",
        report(
            findings=[
                {
                    "claim": "Peak load matters",
                    "relationship": "supports",
                    "source_id": "spike",
                    "evidence": "Peak time was 96 s.",
                }
            ]
        ),
    )
    client.branch(child, "b2", report("A different reading"))
    client.critique(child, review())
    res = client.decide(child, decision("REJECT_ALL"))
    assert res["changes"]["uncited_new_source_ids"] == []
    assert res["changes"]["new_source_ids_in_basis"] == ["spike"]
    assert res["evidence"]["distinct_cited_texts"] == 2
    assert res["changes"]["added_evidence_texts"] == 1


def test_revisit_preserves_the_actual_assignment_and_source_pages(tmp_path):
    client, job = study(
        tmp_path,
        lenses=None,
        branch_count=2,
        domain="coding",
        sources=[Source(**SOURCE), Source(id="long", text="  頭\n" + "字" * 4500 + "  ")],
    )
    work = client.inspect(job, section="assignment", branch_id="b1")["items"][0]
    finish(client, job)
    revised = client.revisit(job, [Source(id="more", text="Second test")])
    view = client.inspect(revised["job_id"], section="assignment", branch_id="b1")
    assert view["items"][0] == work
    source = client.inspect(job, section="sources", source_id="long")
    assert "".join(item["text"] for item in source["items"]) == "  頭\n" + "字" * 4500 + "  "


def test_private_directory_custody_and_parallel_different_branch_writes(tmp_path, non_private):
    shared = tmp_path / "shared"
    shared.mkdir(mode=0o755)
    with non_private(shared), pytest.raises(ValueError):
        LocalResearch(shared)
    assert not list(shared.iterdir())
    client, job = study(tmp_path)
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(
            pool.map(
                lambda bid: LocalResearch(tmp_path).branch(job, bid, report(bid)), ["b2", "b1"]
            )
        )
    assert client.brief(job)["succeeded"] == ["b1", "b2"]
    link = tmp_path / "alias"
    import sys

    if sys.platform == "win32":
        import _winapi

        _winapi.CreateJunction(str(tmp_path), str(link))
    else:
        link.symlink_to(tmp_path, target_is_directory=True)
    with pytest.raises(ValueError, match="symlink|reparse"):
        LocalResearch(link)


def test_agent_can_follow_next_read_and_page_large_material_without_gaps(tmp_path):
    client, job = study(tmp_path, context="x" * 80000)
    brief = client.brief(job)
    read = brief["next_read"]
    assert read["tool"] == "thinkroom_inspect"
    first = client.inspect(**read["arguments"])
    assert first["items"][0]["branch_id"] == "b1"
    offset = 0
    parts = []
    for _ in range(30):
        page = client.inspect(job, "assignment", branch_id="b1", offset=offset, limit=20)
        assert len(json.dumps(page, ensure_ascii=False)) <= 17000
        parts.extend(r["text"] for r in page["items"] if r["kind"] == "context")
        if page["next_offset"] is None:
            break
        assert page["next_offset"] > offset
        offset = page["next_offset"]
    assert "".join(parts) == "x" * 80000
    finish(client, job)
    assert "shared_source" in client.brief(job)["warnings"]


def test_exact_quotes_preserve_indentation_offsets_and_replay_identity(tmp_path):
    quote = "    return True\n"
    source = Source(id="run", text="if valid:\n" + quote)
    client, job = study(tmp_path, sources=[source])

    def code(text):
        return report(
            findings=[
                dict(
                    claim="Only when valid", evidence=text, relationship="supports", source_id="run"
                )
            ]
        )

    with pytest.raises(ValidationError):
        code(" \t\n")
    with pytest.raises(RoomError, match="CITATION_MISMATCH"):
        client.branch(job, "b1", code("\treturn True\n"))
    client.branch(job, "b1", code(quote))
    with pytest.raises(RoomError, match="RESULT_CONFLICT"):
        client.branch(job, "b1", code(quote.strip()))
    client.branch(job, "b2", code(quote))
    client.critique(job, review())
    client.decide(job, decision())
    entry = LocalResearch(tmp_path).inspect(job, "evidence", "b1", "e1")["items"][0]
    assert entry["statement"] == quote
    assert entry["citation"]["start"] == len("if valid:\n")
    assert entry["citation"]["end"] == len(source.text)


def test_live_notebook_checks_for_a_second_name_on_reads_and_writes(tmp_path):
    from thinkroom.agent_tools import catalog

    store, job = study(tmp_path)
    status = catalog(store)["thinkroom_capabilities"]
    duplicate = tmp_path / "another-name"
    duplicate.hardlink_to(store.path)
    try:
        with pytest.raises(ValueError):
            store.brief(job)
        with pytest.raises(ValueError):
            store.branch(job, "b1", report())
        with pytest.raises(ValueError):
            LocalResearch(tmp_path)
        assert status.invoke({}, local=True)["ready"] is False
    finally:
        duplicate.unlink()
    assert status.invoke({}, local=True)["ready"] is True
    assert LocalResearch(tmp_path).brief(job)["pending"] == ["b1", "b2"]


async def test_two_local_callers_share_one_creation_and_replay_on_restart(tmp_path):
    import asyncio
    import sys

    directory = tmp_path / "new-notebook"
    code = (
        "import sys\n"
        "from pathlib import Path\n"
        "from thinkroom.local import LocalResearch\n"
        "print('ready', flush=True)\n"
        "sys.stdin.readline()\n"
        "client = LocalResearch(Path(sys.argv[1]))\n"
        "print(client.research(sys.argv[2], idempotency_key='once')['job_id'])\n"
    )
    callers = []
    try:
        async with asyncio.timeout(30):
            for _ in range(2):
                callers.append(
                    await asyncio.create_subprocess_exec(
                        sys.executable,
                        "-c",
                        code,
                        str(directory),
                        QUESTION,
                        stdin=asyncio.subprocess.PIPE,
                        stdout=asyncio.subprocess.PIPE,
                    )
                )
            for caller in callers:
                assert (await caller.stdout.readline()).rstrip(b"\r\n") == b"ready"
            results = await asyncio.gather(*(p.communicate(b"\n") for p in callers))
            ids = [out.decode().strip() for out, _ in results]
            assert all(p.returncode == 0 for p in callers)
    finally:
        for caller in callers:
            if caller.returncode is None:
                caller.kill()
                await caller.wait()
    fresh = LocalResearch(directory)
    job = fresh.research(QUESTION, idempotency_key="once")["job_id"]
    assert ids == [job, job]
    assert [item["job_id"] for item in fresh.list()["items"]] == [job]


@pytest.mark.parametrize("change", ["PRAGMA user_version=57", "CREATE TABLE added (v TEXT)"])
def test_in_place_schema_change_stops_existing_notebook_clients(tmp_path, change):
    import sqlite3

    from thinkroom.agent_tools import catalog

    client, job = study(tmp_path)
    other = sqlite3.connect(client.path)
    try:
        other.execute(change)
        other.commit()
    finally:
        other.close()
    before = client.path.read_bytes()
    with pytest.raises(ValueError, match="compatible"):
        client.research(QUESTION)
    with pytest.raises(ValueError, match="compatible"):
        client.branch(job, "b1", report())
    with pytest.raises(ValueError, match="compatible"):
        client.list()
    with pytest.raises(ValueError, match="compatible"):
        LocalResearch(tmp_path)
    assert catalog(client)["thinkroom_capabilities"].invoke({}, local=True)["ready"] is False
    assert client.path.read_bytes() == before


def test_distinct_cited_texts_counts_unique_source_bodies_not_spans_or_labels(tmp_path):
    client, job = study(tmp_path, sources=[Source(**SOURCE), Source(id="copy", text=TEXT)])
    client.branch(job, "b1", report())
    snapshot = client.branch(
        job,
        "b2",
        report(
            findings=[
                dict(
                    claim="Retry count",
                    evidence="Only two retries.",
                    relationship="supports",
                    source_id="copy",
                )
            ]
        ),
    )
    counts = snapshot["evidence"]
    assert counts["exact"] == 2 and counts["distinct_cited_texts"] == 1
    assert counts["uncited_source_ids"] == []
