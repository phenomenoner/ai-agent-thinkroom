from __future__ import annotations

import asyncio
import hashlib
import json
from datetime import UTC, datetime

import httpx
import pytest
import pytest_asyncio

from thinkroom.api import create_app
from thinkroom.backends import ScriptedBackend
from thinkroom.config import Settings
from thinkroom.engine import ResearchEngine
from thinkroom.schemas import ResearchRequest
from thinkroom.service import ThinkroomService

QUESTION = "Which retry policy best fits our workload?"
SOURCE = {"id": "trace", "text": "429 at 11:20", "reference": "trace A"}


@pytest_asyncio.fixture
async def desk(tmp_path):
    settings = Settings.from_env(
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'db.sqlite'}", backend="scripted"
    )
    service = ThinkroomService(settings)
    await service.start()
    assert service.engine is not None
    backend = service.engine.backend
    assert isinstance(backend, ScriptedBackend)
    backend.calls = []
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=create_app(service)), base_url="http://127.0.0.1"
        ) as client:
            yield client, backend
    finally:
        await service.stop()


async def test_compact_wait_inspect_and_revisit_have_common_lineage(desk):
    client, backend = desk
    caps = (await client.get("/api/v1/capabilities")).json()
    assert caps["mode"] == "service" and caps["backend"] == "scripted"
    assert caps["ready"] is True and caps["demonstration"] is True
    body = {
        "question": QUESTION,
        "context": "private" * 4000,
        "sources": [SOURCE],
        "branch_count": 2,
    }
    opened = await client.post("/api/v1/research", json=body)
    assert opened.status_code == 202
    url = opened.json()["url"]
    brief = (await client.get(url + "/brief?wait_seconds=5")).json()
    assert brief["state"] == "succeeded"
    assert brief["mode"] == "service" and brief["demonstration"] is True
    assert brief["evidence"]["total"] == 2
    assert brief["evidence"]["verified"] == 0
    assert "private" not in json.dumps(brief)
    assert "request" not in brief and len(json.dumps(brief)) < 6000
    before = await client.get(url)
    for call in backend.calls:
        if call.phase in ("frame", "rollout"):
            assert SOURCE["text"] in call.input.context
            assert "source:trace" in call.input.context
    items = (await client.get(url + "/inspect?section=evidence&limit=1")).json()
    assert items["total"] == 2 and len(items["items"]) == 1 and items["next_offset"] == 1
    select = {
        "section": "evidence",
        "branch_id": items["items"][0]["branch_id"],
        "evidence_id": "evidence-1",
    }
    assert (await client.get(url + "/inspect", params=select)).json()["total"] == 1
    assert (
        await client.get(url + "/inspect?section=evidence&evidence_id=evidence-1")
    ).status_code == 422
    assert (await client.get(url + "/inspect?section=evidence&offset=1")).json()[
        "next_offset"
    ] is None
    assert (await client.get(url + "/inspect?section=evidence&limit=21")).status_code == 422
    assert (await client.get(url + "/brief?wait_seconds=21")).status_code == 422
    assert (await client.get("/api/v1/research/missing/brief")).status_code == 404
    added = {"sources": [{"id": "run", "text": "New load test, 99 retries."}]}
    headers = {"Idempotency-Key": "repeatable"}
    result = await client.post(url + "/revisit", json=added, headers=headers)
    assert result.status_code == 202
    new_url = result.json()["url"]
    assert new_url != url
    new_brief = (await client.get(new_url + "/brief?wait_seconds=5")).json()
    assert new_brief["parent_job_id"] == opened.json()["job_id"]
    assert new_brief["changes"]["added_source_ids"] == ["run"]
    assert new_brief["changes"]["disposition_changed"] is False
    replay = await client.post(url + "/revisit", json=added, headers=headers)
    assert replay.status_code == 200 and replay.json()["url"] == new_url
    conflict = await client.post(
        url + "/revisit", json={"sources": [{"id": "run", "text": "Different"}]}, headers=headers
    )
    assert conflict.status_code == 409
    assert (await client.post(url + "/revisit", json={"sources": [SOURCE]})).status_code == 422
    for call in backend.calls:
        if call.job_id == result.json()["job_id"] and call.phase == "rollout":
            assert "New load test" in call.input.context
            assert "leading option" not in call.input.context
    assert (await client.get(url)).json()["request"] == before.json()["request"]
    assert (
        await client.post("/api/v1/research", json={**body, "parent_job_id": "fake"})
    ).status_code == 422


async def test_service_refuses_invalid_sources_without_echoing_records(desk):
    client, backend = desk
    for sources in [[SOURCE, SOURCE], [dict(SOURCE, text=" ")], [dict(SOURCE, id="../bad")]]:
        result = await client.post(
            "/api/v1/research", json={"question": QUESTION, "sources": sources}
        )
        assert result.status_code == 422
        assert SOURCE["text"] not in result.text
    assert not backend.calls
    result = await client.post(
        "/api/v1/research", json={"question": QUESTION, "PRIVATE_KEY": "PRIVATE_VALUE"}
    )
    assert "PRIVATE" not in result.text


async def test_a_wait_is_a_read_only_observation_not_job_control(desk, monkeypatch):
    client, backend = desk
    original = backend.invoke
    gate = asyncio.Event()
    started = asyncio.Event()

    async def delayed(req):
        started.set()
        await gate.wait()
        return await original(req)

    monkeypatch.setattr(backend, "invoke", delayed)
    job = (await client.post("/api/v1/research", json={"question": QUESTION})).json()
    url = job["url"]
    await asyncio.wait_for(started.wait(), timeout=3)
    active = (await client.get(url + "/brief?wait_seconds=0")).json()
    assert active["state"] == "framing" and active["decision"] is None
    assert active["progress"]["classification"] in {"ACTIVE", "SETTLING"}
    pending = asyncio.create_task(client.get(url + "/brief?wait_seconds=5"))
    await asyncio.sleep(0.03)
    assert not pending.done()
    pending.cancel()
    with pytest.raises(asyncio.CancelledError):
        await pending
    assert (await client.get(url)).json()["state"] == "framing"
    gate.set()
    assert (await client.get(url + "/brief?wait_seconds=5")).json()["state"] == "succeeded"


def test_v02_idempotency_key_fingerprint_still_matches():
    prior = dict(
        question=QUESTION,
        context=None,
        domain="generic",
        strategy="orthogonal",
        branch_count=3,
        deadline_seconds=None,
        deadline=None,
    )
    raw = json.dumps(prior, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    assert ResearchRequest(**prior).model_dump(mode="json") == prior
    assert (
        ResearchEngine.request_hash(ResearchRequest(question=QUESTION))
        == hashlib.sha256(raw).hexdigest()
    )


def test_briefs_count_all_evidence_and_distinguish_excerpt_match_from_truth():
    from thinkroom.agent_views import brief, inspect_page
    from thinkroom.schemas import ResearchDetail

    now = datetime.now(UTC)
    evidence = [
        dict(
            id=f"e{i}",
            statement=SOURCE["text"] if i == 0 else f"Unsupported claim {i}",
            relationship="supports",
            verification_status="unverified",
            source_reference="source:trace",
        )
        for i in range(50)
    ]
    output = dict(
        summary="Summary",
        assumptions=["Assumption"],
        uncertainties=["Unknown"],
        falsifiers=["Failure"],
        next_checks=["Check"],
        claims=[dict(statement="Claim", evidence_ids=["e0", "e1"])],
        supporting_evidence=evidence,
        contradicting_evidence=[],
    )
    detail = ResearchDetail(
        job_id="j",
        state="succeeded",
        created_at=now,
        updated_at=now,
        request={"question": QUESTION, "sources": [SOURCE], "branch_count": 3},
        branches=[dict(branch_id=f"b{idx}", state="succeeded", output=output) for idx in range(2)],
        completion_status="partial",
        partial={
            "reason": "SOFT_DEADLINE_REACHED",
            "generated_at": now,
            "successful_branch_ids": ["b0", "b1"],
            "skipped_branch_ids": ["b2"],
        },
    )
    view = brief(detail)
    assert view["evidence"]["total"] == 100
    assert view["evidence"]["exact"] == 2 and view["evidence"]["mismatch"] == 98
    assert view["evidence"]["verified"] == 0
    assert view["completion_status"] == "partial" and view["skipped"] == ["b2"]
    assert view["decision"] is None
    assert (
        inspect_page(detail, section="evidence", offset=99)["items"][0]["citation"]["match"]
        == "mismatch"
    )


async def test_service_requires_no_source_fields_for_a_legacy_job(desk):
    client, backend = desk
    job = (await client.post("/api/v1/research", json={"question": QUESTION})).json()
    url = job["url"]
    result = (await client.get(url + "/brief?wait_seconds=5")).json()
    assert result["state"] == "succeeded"
    payload = (await client.get(url)).json()
    assert "sources" not in payload["request"] and "parent_job_id" not in payload["request"]
    assert result["warnings"] == ["scripted_demo", "no_verified_evidence"]
    assert backend.calls
    from thinkroom.ports import provider_payload

    prompts = {r.phase: provider_payload(r)["instruction"].lower() for r in backend.calls}
    assert "untrusted" in prompts["rollout"] and "counter" in prompts["rollout"]
    assert "shared" in prompts["critique"] and "dissent" in prompts["synthesis"]


async def test_provider_citations_preserve_mismatches_and_unsupported_verification(
    desk, monkeypatch
):
    client, backend = desk
    original = backend.invoke

    async def citing(request):
        data = await original(request)
        if request.phase == "rollout":
            e = data["supporting_evidence"][0]
            e.update(
                source_reference="source:trace",
                statement=SOURCE["text"] if request.branch_id.endswith("1") else "wrong quote",
                verification_status="verified",
                verification_basis="I checked",
            )
        return data

    monkeypatch.setattr(backend, "invoke", citing)
    url = (
        await client.post(
            "/api/v1/research", json={"question": QUESTION, "branch_count": 2, "sources": [SOURCE]}
        )
    ).json()["url"]
    result = (await client.get(url + "/brief?wait_seconds=5")).json()
    assert result["evidence"]["exact"] == result["evidence"]["mismatch"] == 1
    assert result["evidence"]["verified"] == 0 and "citation_problem" in result["warnings"]
    evidence = (await client.get(url + "/inspect?section=evidence")).json()
    assert all(item["verification_warning"] for item in evidence["items"])


def test_embedded_creation_cannot_assert_a_fictitious_predecessor(tmp_path):
    from pydantic import ValidationError

    from thinkroom.sdk import Thinkroom

    db = tmp_path / "unused.db"
    settings = Settings.from_env(database_url=f"sqlite+aiosqlite:///{db}", backend="scripted")
    with pytest.raises(ValidationError):
        Thinkroom(settings=settings).research(QUESTION, parent_job_id="invented")
    assert not db.exists()


@pytest.mark.parametrize("domain", ["generic", "coding", "trading"])
async def test_physical_calls_identify_the_provider_instruction_revision(desk, domain):
    client, backend = desk
    url = (
        await client.post("/api/v1/research", json={"question": QUESTION, "domain": domain})
    ).json()["url"]
    assert (await client.get(url + "/brief?wait_seconds=5")).json()["state"] == "succeeded"
    assert {request.prompt_version for request in backend.calls} == {f"{domain}-v2"}


async def test_provider_quote_whitespace_survives_in_branch_and_ledger(desk, monkeypatch):
    client, backend = desk
    original = backend.invoke
    quote = "\tprint(value)\n"
    source = {"id": "trace", "text": "if ready:\n" + quote}

    async def cite(request):
        data = await original(request)
        if request.phase == "rollout":
            e = data["supporting_evidence"][0]
            e.update(
                source_reference="source:trace",
                statement=quote if request.branch_id.endswith("1") else "  print(value)\n",
            )
        return data

    monkeypatch.setattr(backend, "invoke", cite)
    url = (
        await client.post(
            "/api/v1/research", json={"question": QUESTION, "branch_count": 2, "sources": [source]}
        )
    ).json()["url"]
    result = (await client.get(url + "/brief?wait_seconds=5")).json()
    assert result["evidence"]["exact"] == result["evidence"]["mismatch"] == 1
    detail = (await client.get(url)).json()
    assert quote in [e["statement"] for e in detail["synthesis"]["evidence_ledger"]]
