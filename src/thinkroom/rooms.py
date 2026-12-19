"""Pure state transitions for a research room run by its calling agent."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import Field, ValidationError

from .decision import DecisionFrame, Resolution
from .decision import EvidenceRef as EvidenceRef
from .decision import RoomError as RoomError
from .evidence import citation, ledger_for
from .packs import get_pack
from .schemas import (
    AttemptRecordV1,
    BoundedText,
    BranchOutputV1,
    ClaimV1,
    CritiqueOutputV1,
    DecisionContent,
    EvidenceStatus,
    EvidenceV1,
    FrameOutputV1,
    JobState,
    PerspectiveV1,
    ResearchBranchV1,
    ResearchDetail,
    ResearchRequest,
    Source,
    StrictModel,
    SynthesisOutputV1,
    TerminalErrorV1,
    TransitionRecordV1,
    VerbatimText,
)
from .schemas import (
    Critique as Critique,
)

TERMINAL = {JobState.SUCCEEDED, JobState.FAILED, JobState.CANCELLED}


class Finding(StrictModel):
    claim: str = Field(min_length=1, max_length=2000)
    evidence: Annotated[VerbatimText, Field(max_length=2000)]
    relationship: Literal["supports", "contradicts"]
    source_id: str | None = Field(default=None, pattern=r"^[a-z][a-z0-9_-]{0,63}$")


class BranchReport(StrictModel):
    summary: BoundedText
    findings: list[Finding] = Field(min_length=1, max_length=8)
    assumption: BoundedText
    uncertainty: BoundedText
    falsifier: BoundedText
    next_check: BoundedText


class Failure(StrictModel):
    error: BoundedText


class Decision(DecisionContent, Resolution):
    basis: list[EvidenceRef] = Field(min_length=1, max_length=48)


def _receipt(item: StrictModel) -> str:
    # Legacy decisions did not have the optional resolution keys.
    data = item.model_dump(mode="json")
    if (
        isinstance(item, Decision)
        and item.choice is None
        and not item.updates
        and not item.dismissed
    ):
        for key in Resolution.model_fields:
            del data[key]
    return fingerprint(data)


def fingerprint(data: object) -> str:
    return hashlib.sha256(
        json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()


def revisit_request(parent: ResearchDetail, sources: list[Source]) -> ResearchRequest:
    if parent.state != JobState.SUCCEEDED or not parent.synthesis:
        raise RoomError("WRONG_PHASE")
    if not sources:
        raise RoomError("INVALID_ARGUMENT")
    combined = [*parent.request.sources, *sources]
    if len({s.id for s in combined}) != len(combined):
        raise RoomError("DUPLICATE_SOURCE")
    try:
        return ResearchRequest(
            question=parent.request.question,
            context=parent.request.context,
            domain=parent.request.domain,
            strategy=parent.request.strategy,
            branch_count=parent.request.branch_count,
            parent_job_id=parent.job_id,
            sources=combined,
        )
    except ValidationError:
        raise RoomError("CONTEXT_LIMIT") from None


def _branch_output(report: BranchReport, request: ResearchRequest) -> BranchOutputV1:
    sources = {s.id: s for s in request.sources}
    claims: dict[str, list[str]] = {}
    evidence: list[EvidenceV1] = []
    for i, item in enumerate(report.findings, 1):
        key = item.source_id
        row = EvidenceV1(
            id=f"e{i}",
            statement=item.evidence,
            relationship=item.relationship,
            source_reference=f"source:{key}" if key else None,
            verification_status=EvidenceStatus.UNVERIFIED,
        )
        if key and citation(row, sources)["match"] != "exact":
            raise RoomError("CITATION_MISMATCH")
        claims.setdefault(item.claim, []).append(row.id)
        evidence.append(row)
    return BranchOutputV1(
        summary=report.summary,
        claims=[ClaimV1(statement=k, evidence_ids=v) for k, v in claims.items()],
        supporting_evidence=[e for e in evidence if e.relationship == "supports"],
        contradicting_evidence=[e for e in evidence if e.relationship == "contradicts"],
        assumptions=[report.assumption],
        uncertainties=[report.uncertainty],
        falsifiers=[report.falsifier],
        next_checks=[report.next_check],
    )


def _lenses(request: ResearchRequest, labels: list[str] | None) -> list[PerspectiveV1]:
    pack = get_pack(request.domain)
    if labels is None:
        return [
            p.model_copy(update={"id": f"b{i}"})
            for i, p in enumerate(pack.fallbacks(request.branch_count), 1)
        ]
    if len(labels) != request.branch_count or any(not 1 <= len(s.strip()) <= 240 for s in labels):
        raise RoomError("INVALID_ARGUMENT")
    if len({" ".join(s.casefold().split()) for s in labels}) != len(labels):
        raise RoomError("DUPLICATE_LENS")
    return [
        PerspectiveV1(
            id=f"b{i}",
            title=label,
            hypothesis=label,
            approach="Test this perspective against the shared material. Look for counterevidence.",
            differentiator=label,
        )
        for i, label in enumerate(labels, 1)
    ]


class Room(StrictModel):
    """One durable, single-attempt study. The store commits a whole transition or nothing."""

    schema_version: Literal[1] = 1
    detail: ResearchDetail
    decision_frame: DecisionFrame | None = None
    added_source_ids: list[str] = Field(default_factory=list, max_length=12)
    resolution: Resolution | None = None
    receipts: dict[str, str] = Field(default_factory=dict)
    basis: list[EvidenceRef] = Field(default_factory=list)

    @classmethod
    def open(
        cls,
        request: ResearchRequest,
        lenses: list[str] | None,
        *,
        inherited: list[PerspectiveV1] | None = None,
        frame: DecisionFrame | None = None,
        added_source_ids: list[str] | None = None,
    ) -> Room:
        pack = get_pack(request.domain)
        now = datetime.now(UTC)
        attempt_id = str(uuid4())
        job_id = str(uuid4())
        detail = ResearchDetail(
            job_id=job_id,
            created_at=now,
            updated_at=now,
            attempt_id=attempt_id,
            attempt_number=1,
            attempts=[
                AttemptRecordV1(
                    job_id=job_id,
                    attempt_id=attempt_id,
                    number=1,
                    state="active",
                    started_at=now,
                    backend="host",
                    model="caller-supplied",
                )
            ],
            request=request,
            state=JobState.FRAMING,
            frame=FrameOutputV1(
                decision=request.question[:4000],
                scope=pack.guidance,
                constraints=[pack.safety],
                success_criteria=["A falsifiable decision with traceable evidence and dissent."],
                ambiguities=["Which missing facts could reverse the decision?"],
                research_questions=[request.question[:4000]],
            ),
            perspectives=inherited if inherited is not None else _lenses(request, lenses),
        )
        room = cls(detail=detail, decision_frame=frame, added_source_ids=added_source_ids or [])
        room._transition(JobState.ROLLING_OUT)
        return room

    def _transition(self, state: JobState) -> None:
        d = self.detail
        now = datetime.now(UTC)
        d.transitions.append(
            TransitionRecordV1(
                id=len(d.transitions) + 1,
                job_id=d.job_id,
                attempt_id=d.attempt_id,
                from_state=d.state,
                to_state=state,
                at=now,
            )
        )
        d.state = state
        d.updated_at = now
        if state in TERMINAL:
            attempt = d.attempts[0]
            attempt.state = "terminal"
            attempt.outcome = state.value
            attempt.ended_at = now

    def _replay(self, key: str, item: StrictModel, phase: JobState) -> bool:
        existing = self.receipts.get(key)
        if existing is not None:
            if existing != _receipt(item):
                raise RoomError("RESULT_CONFLICT")
            return True
        if self.detail.state != phase:
            raise RoomError("WRONG_PHASE")
        return False

    def _record(self, key: str, item: StrictModel) -> None:
        self.receipts[key] = _receipt(item)
        self.detail.updated_at = datetime.now(UTC)

    def branch(self, branch_id: str, report: BranchReport | Failure) -> None:
        d = self.detail
        if branch_id not in {p.id for p in d.perspectives}:
            raise RoomError("BRANCH_NOT_FOUND")
        if self._replay(branch_id, report, JobState.ROLLING_OUT):
            return
        if isinstance(report, Failure):
            branch = ResearchBranchV1(branch_id=branch_id, state="failed", error=report.error)
        else:
            branch = ResearchBranchV1(
                branch_id=branch_id, state="succeeded", output=_branch_output(report, d.request)
            )
        d.branches.append(branch)
        d.branches.sort(key=lambda b: b.branch_id)
        self._record(branch_id, report)
        if len(d.branches) == d.request.branch_count:
            if not any(b.output for b in d.branches):
                d.terminal_error = TerminalErrorV1(
                    code="NO_SUCCESSFUL_BRANCHES", message="All branches failed."
                )
                self._transition(JobState.FAILED)
            else:
                self._transition(JobState.CRITIQUING)

    def critique(self, review: Critique) -> None:
        if self._replay("critique", review, JobState.CRITIQUING):
            return
        d = self.detail
        successful = [b.branch_id for b in d.branches if b.output]
        if sorted(a.branch_id for a in review.branch_assessments) != sorted(successful):
            raise RoomError("INCOMPLETE_COVERAGE")
        d.critique = CritiqueOutputV1(**review.model_dump(), consumed_branch_ids=successful)
        d.critique_id = str(uuid4())
        self._record("critique", review)
        self._transition(JobState.SYNTHESIZING)

    def decide(self, proposal: Decision) -> None:
        if self._replay("decision", proposal, JobState.SYNTHESIZING):
            return
        d = self.detail
        successful = [(b.branch_id, b.output) for b in d.branches if b.output is not None]
        ledger, uncertainties = ledger_for(successful, proposal.uncertainties)
        available = {(item.branch_id, item.evidence_id) for item in ledger}
        selected = {(item.branch_id, item.evidence_id) for item in proposal.basis}
        if len(selected) != len(proposal.basis) or not selected <= available:
            raise RoomError("UNKNOWN_EVIDENCE")
        proposal.check(
            self.decision_frame, proposal.disposition, successful, selected, self.added_source_ids
        )
        assert d.attempt_id and d.critique_id
        d.synthesis = SynthesisOutputV1(
            **proposal.model_dump(exclude={"basis", "uncertainties", *Resolution.model_fields}),
            uncertainties=uncertainties,
            source_attempt_id=d.attempt_id,
            consumed_branch_ids=[bid for bid, _ in successful],
            consumed_critique_id=d.critique_id,
            evidence_ledger=ledger,
        )
        if self.decision_frame:
            self.resolution = Resolution(
                choice=proposal.choice, dismissed=proposal.dismissed, updates=proposal.updates
            )
        self.basis = proposal.basis
        self._record("decision", proposal)
        d.completion_status = "complete" if len(successful) == d.request.branch_count else "partial"
        self._transition(JobState.SUCCEEDED)

    def cancel(self) -> None:
        if self.detail.state not in TERMINAL:
            self._transition(JobState.CANCELLED)
