"""Bounded, read-only views of a single attempt. No transport or storage dependencies."""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Iterator, Sequence
from typing import Any, Literal

from .decision import Resolution
from .evidence import citation, source_digest
from .packs import get_pack
from .rooms import TERMINAL, EvidenceRef, Room, RoomError
from .schemas import EvidenceV1, JobState, ResearchDetail

Section = Literal[
    "assignment",
    "sources",
    "branches",
    "claims",
    "evidence",
    "checks",
    "critique",
    "decision",
    "changes",
]
Relationship = Literal["supports", "contradicts"]
Row = dict[str, Any]


def _short(value: str, width: int = 240) -> str:
    return value if len(value) <= width else value[: width - 1] + "…"


def _top(values: Sequence[str]) -> list[str]:
    return [_short(item, 180) for item in values[:2]]


def _branch_id(local: bool, perspective_id: str) -> str:
    return perspective_id if local else f"branch-{perspective_id}"


def _evidence(d: ResearchDetail) -> Iterator[tuple[str, EvidenceV1, list[int]]]:
    for branch in d.branches:
        if not (output := branch.output):
            continue
        claims: dict[str, list[int]] = defaultdict(list)
        for i, claim in enumerate(output.claims, 1):
            for key in claim.evidence_ids:
                claims[key].append(i)
        for e in output.supporting_evidence + output.contradicting_evidence:
            yield branch.branch_id, e, claims[e.id]


def _evidence_counts(d: ResearchDetail) -> Row:
    counts = dict.fromkeys(
        (
            "total",
            "supports",
            "contradicts",
            "verified",
            "unverified",
            "not_applicable",
            "exact",
            "missing",
            "unlinked",
            "mismatch",
        ),
        0,
    )
    sources = {s.id: s for s in d.request.sources}
    uses: dict[str, set[str]] = defaultdict(set)
    cited_texts: set[str] = set()
    for bid, e, _ in _evidence(d):
        match = citation(e, sources)
        counts["total"] += 1
        counts[e.relationship] += 1
        counts[e.verification_status.value] += 1
        counts[match["match"]] += 1
        if match["match"] == "exact":
            uses[match["source_id"]].add(bid)
            cited_texts.add(match["sha256"])
    return {
        **counts,
        "shared_sources": sorted(s for s, bids in uses.items() if len(bids) > 1),
        "distinct_cited_texts": len(cited_texts),
        "uncited_source_ids": sorted(sources.keys() - uses.keys()),
    }


def _changes(
    d: ResearchDetail, parent: ResearchDetail | None, basis: Sequence[EvidenceRef]
) -> Row | None:
    if not d.request.parent_job_id or d.state != JobState.SUCCEEDED or not d.synthesis:
        return None
    if not parent or parent.job_id != d.request.parent_job_id or not parent.synthesis:
        return {"parent_available": False}
    before = parent.synthesis
    after = d.synthesis
    previous_ids = {s.id for s in parent.request.sources}
    added = {s.id: s for s in d.request.sources if s.id not in previous_ids}
    cited = {
        (bid, e.id): match["source_id"]
        for bid, e, _ in _evidence(d)
        if (match := citation(e, added))["match"] == "exact"
    }
    selected = {(item.branch_id, item.evidence_id) for item in basis}
    old = {(e.source_reference, e.statement, e.relationship) for _, e, _ in _evidence(parent)}
    new = {(e.source_reference, e.statement, e.relationship) for _, e, _ in _evidence(d)}
    return {
        "parent_available": True,
        "previous_disposition": before.disposition.value,
        "disposition_changed": before.disposition != after.disposition,
        "recommendation_text_changed": before.recommendation != after.recommendation,
        "added_source_ids": list(added),
        "uncited_new_source_ids": sorted(added.keys() - set(cited.values())),
        "new_source_ids_in_basis": sorted({cited[key] for key in selected if key in cited})
        if basis
        else None,
        "added_evidence_texts": len(new - old),
        "removed_evidence_texts": len(old - new),
    }


def _sealed(d: ResearchDetail, local: bool) -> bool:
    if local:
        return len(d.branches) != d.request.branch_count
    return d.state in {JobState.QUEUED, JobState.FRAMING, JobState.ROLLING_OUT}


def _next(d: ResearchDetail, local: bool) -> str:
    if d.state in TERMINAL:
        return "inspect" if d.state == JobState.SUCCEEDED else "stop"
    if not local:
        return "wait"
    return {
        JobState.ROLLING_OUT: "submit_branch",
        JobState.CRITIQUING: "critique",
        JobState.SYNTHESIZING: "decide",
    }.get(d.state, "inspect")


def _next_read(d: ResearchDetail, local: bool, pending: list[str]) -> Row | None:
    """Offer only safe, literal read operations, never a provider-supplied tool call."""
    if not local and d.state not in TERMINAL:
        return {"tool": "thinkroom_brief", "arguments": {"job_id": d.job_id, "wait_seconds": 20}}
    if d.state in {JobState.FAILED, JobState.CANCELLED}:
        return None
    args: Row = {"job_id": d.job_id}
    if local and pending and d.state == JobState.ROLLING_OUT:
        args.update(section="assignment", branch_id=pending[0])
    elif d.state == JobState.CRITIQUING:
        args.update(section="branches")
    elif d.state == JobState.SYNTHESIZING:
        args.update(section="critique")
    else:
        args.update(section="decision" if d.synthesis else "checks")
    return {"tool": "thinkroom_inspect", "arguments": args}


def _process(room: Room, sealed: bool, previous: Resolution | None) -> Row:
    frame = room.decision_frame
    if frame is None:
        return {"framed": False}
    result: Row = {
        "framed": True,
        "options": frame.options,
        "uncertain_option": frame.uncertain_option,
        "authorship": frame.authorship,
        "authorship_verified": False,
        "added_source_ids": room.added_source_ids,
    }
    if sealed:
        return result
    d = room.detail
    result["counterevidence"] = [
        {"branch_id": b.branch_id, "evidence_id": e.id}
        for b in d.branches
        if b.output
        for e in b.output.contradicting_evidence
    ]
    # Multiple documents may just repeat one record. Never infer independence from IDs.
    groups: dict[tuple[str, str], list[str]] = defaultdict(list)
    for source in d.request.sources:
        groups[("text", source_digest(source))].append(source.id)
        if source.reference:
            groups[("reference", source.reference)].append(source.id)
    result["overlap"] = [
        {"same": kind, "source_ids": ids} for (kind, _), ids in groups.items() if len(ids) > 1
    ]
    if room.resolution and previous:
        result["choice_changed"] = previous.choice != room.resolution.choice
        result["previous_choice"] = previous.choice
    return result


def brief(
    d: ResearchDetail,
    *,
    local: bool = False,
    parent: ResearchDetail | None = None,
    basis: Sequence[EvidenceRef] = (),
    room: Room | None = None,
    previous: Resolution | None = None,
) -> Row:
    """Surface uncertainty prominently. Do not echo source material or the request context."""
    sealed = _sealed(d, local)
    done = {b.branch_id for b in d.branches}
    skipped = d.partial.skipped_branch_ids if d.partial else []
    pending = [
        _branch_id(local, p.id)
        for p in d.perspectives
        if _branch_id(local, p.id) not in done and _branch_id(local, p.id) not in skipped
    ]
    backend = next((a.backend for a in d.attempts if a.attempt_id == d.attempt_id), None)
    progress = d.progress
    decision: Row | None = None
    if not sealed and d.state == JobState.SUCCEEDED and (syn := d.synthesis):
        decision = {
            "disposition": syn.disposition.value,
            "recommendation": _short(syn.recommendation, 600),
            "rationale": _short(syn.rationale, 360),
            "disagreements": _top(syn.disagreements),
            "uncertainties": _top(syn.uncertainties),
            "falsifiers": _top(syn.falsifiers),
            "next_actions": _top(syn.next_actions),
            "basis": [ref.model_dump() for ref in basis[:6]],
            "basis_count": len(basis),
        }
        if room and room.resolution:
            decision["choice"] = room.resolution.choice
    checks: list[str] = []
    warnings: list[str] = []
    counts = None if sealed else _evidence_counts(d)
    if local:
        warnings.append("caller_supplied")
    if backend == "scripted":
        warnings.append("scripted_demo")
    if d.completion_status == "partial" or any(b.state == "failed" for b in d.branches):
        warnings.append("incomplete_coverage")
    if counts and counts["total"]:
        if not counts["verified"]:
            warnings.append("no_verified_evidence")
        if counts["mismatch"] or counts["missing"]:
            warnings.append("citation_problem")
        if counts["shared_sources"]:
            warnings.append("shared_source")
    if not sealed:
        if d.critique:
            checks.extend(d.critique.discriminating_evidence)
        checks.extend(check for b in d.branches if b.output for check in b.output.next_checks)
    return {
        "mode": "local" if local else "service",
        **({"process": _process(room, sealed, previous)} if room else {}),
        "job_id": d.job_id,
        "attempt_id": d.attempt_id,
        "parent_job_id": d.request.parent_job_id,
        "state": d.state.value,
        "completion_status": d.completion_status,
        "domain": d.request.domain,
        "question": _short(d.request.question),
        "backend": backend,
        "demonstration": backend == "scripted" if backend else None,
        "authorship": "caller_supplied"
        if local
        else ("scripted" if backend == "scripted" else "provider"),
        "branch_count": d.request.branch_count,
        "sealed": sealed,
        "pending": pending if d.state not in TERMINAL else [],
        "succeeded": [b.branch_id for b in d.branches if b.state == "succeeded"],
        "failed": [b.branch_id for b in d.branches if b.state == "failed"],
        "skipped": skipped,
        "skipped_phases": d.partial.skipped_phases if d.partial else [],
        "error_code": d.terminal_error.code if d.terminal_error else None,
        "progress": {
            "classification": progress.classification.value,
            "substate": progress.substate.value,
            "active": progress.active,
            "queued": progress.queued,
            "last_progress_at": progress.last_progress_at.isoformat(),
        }
        if progress
        else None,
        "decision": decision,
        "evidence": counts,
        "warnings": warnings,
        "next_read": _next_read(d, local, pending),
        "checks": _top(list(dict.fromkeys(checks))),
        "changes": _changes(d, parent, basis) if not sealed else None,
        "next": _next(d, local),
    }


def _chunks(kind: str, text: str, **fields: Any) -> Iterator[Row]:
    for pos in range(0, len(text), 2000):
        yield {"kind": kind, **fields, "start": pos, "text": text[pos : pos + 2000]}


def _fields(data: Any, names: Sequence[str]) -> Iterator[Row]:
    for name in names:
        value = getattr(data, name)
        if isinstance(value, str):
            yield from _chunks(name, value)
        else:
            for i, item in enumerate(value, 1):
                yield from _chunks(name, item, index=i)


def _assignments(d: ResearchDetail, branch_id: str | None, local: bool) -> Iterator[Row]:
    p = next((p for p in d.perspectives if _branch_id(local, p.id) == branch_id), None)
    if p is None:
        raise RoomError("BRANCH_NOT_FOUND")
    pack = get_pack(d.request.domain)
    yield {
        "kind": "lens",
        "branch_id": branch_id,
        "title": p.title,
        "approach": p.approach,
        "hypothesis": p.hypothesis,
        "guidance": pack.guidance,
        "safety": pack.safety,
    }
    yield from _chunks("question", d.request.question)
    if d.request.context:
        yield from _chunks("context", d.request.context)
    for source in d.request.sources:
        yield {
            "kind": "source",
            "source_id": source.id,
            "reference": source.reference,
            "characters": len(source.text),
            "sha256": source_digest(source),
        }


def _rows(
    d: ResearchDetail,
    section: Section,
    local: bool,
    branch_id: str | None,
    evidence_id: str | None,
    source_id: str | None,
    relationship: Relationship | None,
    basis: Sequence[EvidenceRef],
    parent: ResearchDetail | None,
    room: Room | None,
    previous: Resolution | None,
) -> Iterator[Row]:
    sources = {s.id: s for s in d.request.sources}
    if section == "assignment":
        for item in _assignments(d, branch_id, local):
            if item["kind"] == "lens" and room and room.decision_frame:
                frame = room.decision_frame
                idx = next(i for i, p in enumerate(d.perspectives) if p.id == branch_id)
                item.update(
                    options=frame.options,
                    uncertain_option=frame.uncertain_option,
                    decision_rule=frame.decision_rule,
                    test=frame.test,
                    prediction=frame.hypotheses[idx].prediction,
                )
            yield item
    elif section == "sources":
        for s in sources.values():
            if source_id is None:
                yield {
                    "source_id": s.id,
                    "reference": s.reference,
                    "characters": len(s.text),
                    "sha256": source_digest(s),
                }
            elif source_id == s.id:
                yield from _chunks(
                    "source", s.text, source_id=s.id, reference=s.reference, sha256=source_digest(s)
                )
    elif section == "evidence":
        for bid, e, claims in _evidence(d):
            if (
                (evidence_id and e.id != evidence_id)
                or (branch_id and bid != branch_id)
                or (relationship and e.relationship != relationship)
            ):
                continue
            linked = citation(e, sources)
            if source_id and source_id != linked.get("source_id"):
                continue
            yield {
                "branch_id": bid,
                "evidence_id": e.id,
                "statement": e.statement,
                "relationship": e.relationship,
                "claims": claims,
                "source_label": e.source_label,
                "source_reference": e.source_reference,
                "verification_status": e.verification_status.value,
                "verification_basis": e.verification_basis,
                "verification_warning": e.verification_warning,
                "citation": linked,
            }
    elif section in {"claims", "branches", "checks"}:
        for branch in d.branches:
            bid = branch.branch_id
            if branch_id and bid != branch_id:
                continue
            out = branch.output
            if section == "branches":
                perspective = next(
                    (p for p in d.perspectives if _branch_id(local, p.id) == bid), None
                )
                fields = {
                    "branch_id": bid,
                    "state": branch.state,
                    "title": perspective.title if perspective else None,
                }
                if out:
                    yield from _chunks("summary", out.summary, **fields)
                else:
                    yield {**fields, "error": branch.error}
            elif out and section == "claims":
                for i, claim in enumerate(out.claims, 1):
                    yield {
                        "branch_id": bid,
                        "claim": i,
                        "statement": claim.statement,
                        "evidence_ids": claim.evidence_ids,
                    }
            elif out:
                for row in _fields(
                    out, ("assumptions", "uncertainties", "falsifiers", "next_checks")
                ):
                    yield {"branch_id": bid, **row}
    elif section == "critique" and d.critique:
        yield from _fields(
            d.critique,
            (
                "agreements",
                "contradictions",
                "unsupported_claims",
                "blind_spots",
                "discriminating_evidence",
            ),
        )
        for a in d.critique.branch_assessments:
            for row in _fields(a, ("strengths", "weaknesses")):
                yield {"branch_id": a.branch_id, "support_level": a.support_level, **row}
    elif section == "decision" and d.synthesis and d.state == JobState.SUCCEEDED:
        syn = d.synthesis
        yield {
            "kind": "decision",
            **({"choice": room.resolution.choice} if room and room.resolution else {}),
            "disposition": syn.disposition.value,
            "basis": [r.model_dump() for r in basis],
            "consumed_branch_ids": syn.consumed_branch_ids,
        }
        if room and room.resolution:
            for dismissal in room.resolution.dismissed:
                yield {"kind": "dismissal", **dismissal.model_dump()}
            for update in room.resolution.updates:
                yield {"kind": "source_impact", **update.model_dump()}
        yield from _fields(
            syn,
            (
                "recommendation",
                "rationale",
                "disagreements",
                "uncertainties",
                "falsifiers",
                "next_actions",
            ),
        )
        for rank, alt in enumerate(syn.ranked_alternatives, 1):
            for row in _fields(alt, ("title", "description", "tradeoffs")):
                yield {"alternative": rank, **row}
    elif section == "changes" and (change := _changes(d, parent, basis)):
        if room and room.resolution and previous:
            change["before_choice"] = previous.choice
            change["after_choice"] = room.resolution.choice
            change["choice_changed"] = previous.choice != room.resolution.choice
        yield change
        if room and room.resolution:
            for update in room.resolution.updates:
                yield {"kind": "source_impact", **update.model_dump()}
        if change["parent_available"] and parent and parent.synthesis and d.synthesis:
            for version, syn in (("before", parent.synthesis), ("after", d.synthesis)):
                for row in _fields(
                    syn, ("recommendation", "uncertainties", "disagreements", "next_actions")
                ):
                    yield {"version": version, **row}


def inspect_page(
    d: ResearchDetail,
    *,
    section: Section,
    branch_id: str | None = None,
    evidence_id: str | None = None,
    source_id: str | None = None,
    relationship: Relationship | None = None,
    offset: int = 0,
    limit: int = 5,
    local: bool = False,
    basis: Sequence[EvidenceRef] = (),
    parent: ResearchDetail | None = None,
    room: Room | None = None,
    previous: Resolution | None = None,
) -> Row:
    if not 1 <= limit <= 20 or offset < 0:
        raise RoomError("INVALID_ARGUMENT")
    if section not in {"assignment", "sources"} and _sealed(d, local):
        raise RoomError("SEALED")
    if (
        branch_id is not None
        and section not in {"assignment", "claims", "branches", "checks", "evidence"}
        or source_id is not None
        and section not in {"sources", "evidence"}
        or relationship is not None
        and section != "evidence"
        or evidence_id is not None
        and (section != "evidence" or not branch_id or not evidence_id)
    ):
        raise RoomError("INVALID_ARGUMENT")
    if branch_id is not None and branch_id not in {
        *(_branch_id(local, p.id) for p in d.perspectives),
        *(b.branch_id for b in d.branches),
    }:
        raise RoomError("BRANCH_NOT_FOUND")
    if source_id is not None and source_id not in {s.id for s in d.request.sources}:
        raise RoomError("SOURCE_NOT_FOUND")
    total = 0
    page: list[Row] = []
    # Return a contiguous prefix. One large schema-bounded record can occupy its own page.
    remaining = 16000
    for row in _rows(
        d,
        section,
        local,
        branch_id,
        evidence_id,
        source_id,
        relationship,
        basis,
        parent,
        room,
        previous,
    ):
        if offset <= total and len(page) < limit and remaining > 0:
            remaining -= len(json.dumps(row, ensure_ascii=False))
            if not page or remaining >= 0:
                page.append(row)
        total += 1
    return {
        "job_id": d.job_id,
        "attempt_id": d.attempt_id,
        "section": section,
        "items": page,
        "total": total,
        "next_offset": offset + len(page) if offset + len(page) < total else None,
    }
