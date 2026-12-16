from __future__ import annotations

import json
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue, StringConstraints, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


BoundedText = Annotated[str, Field(min_length=1, max_length=4000)]
BoundedItem = Annotated[str, Field(min_length=1, max_length=4000)]
BoundedId = Annotated[str, Field(min_length=1, max_length=128)]
# Quote identity, offsets and retry receipts depend on every character.
VerbatimText = Annotated[
    str,
    StringConstraints(strip_whitespace=False, min_length=1, max_length=4000, pattern=r"\S"),
]


def text(min_len: int = 1, max_len: int = 4000) -> Any:
    return Field(min_length=min_len, max_length=max_len)


class EvidenceStatus(StrEnum):
    VERIFIED = "verified"
    UNVERIFIED = "unverified"
    NOT_APPLICABLE = "not_applicable"


class Disposition(StrEnum):
    RECOMMEND = "RECOMMEND"
    COMBINE = "COMBINE"
    REJECT_ALL = "REJECT_ALL"
    NEED_MORE_EVIDENCE = "NEED_MORE_EVIDENCE"


class JobState(StrEnum):
    QUEUED = "queued"
    FRAMING = "framing"
    ROLLING_OUT = "rolling_out"
    CRITIQUING = "critiquing"
    SYNTHESIZING = "synthesizing"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ProgressClassification(StrEnum):
    PRESUMED_DEAD = "PRESUMED_DEAD"
    STALLED = "STALLED"
    DEGRADED = "DEGRADED"
    SLOW = "SLOW"
    ACTIVE = "ACTIVE"
    SETTLING = "SETTLING"
    TERMINAL = "TERMINAL"


class ProgressSubstate(StrEnum):
    WAITING_FOR_SLOT = "WAITING_FOR_SLOT"
    PRIMARY_ACTIVE = "PRIMARY_ACTIVE"
    PRIMARY_TIMEOUT = "PRIMARY_TIMEOUT"
    FALLBACK_ACTIVE = "FALLBACK_ACTIVE"
    SCHEMA_REPAIR_ACTIVE = "SCHEMA_REPAIR_ACTIVE"
    PRIMARY_CIRCUIT_OPEN = "PRIMARY_CIRCUIT_OPEN"
    PRESUMED_DEAD = "PRESUMED_DEAD"
    SETTLING = "SETTLING"


class EvidenceV1(StrictModel):
    schema_version: Literal[1] = 1
    id: str = Field(pattern=r"^[a-z][a-z0-9_-]{0,63}$")
    statement: VerbatimText
    relationship: Literal["supports", "contradicts"]
    source_label: str | None = Field(default=None, min_length=1, max_length=4000)
    source_reference: str | None = Field(default=None, min_length=1, max_length=2048)
    verification_status: EvidenceStatus
    verification_basis: str | None = Field(default=None, min_length=1, max_length=4000)
    verification_warning: str | None = Field(default=None, min_length=1, max_length=4000)

    @model_validator(mode="after")
    def verified_has_basis(self) -> EvidenceV1:
        if self.verification_status is EvidenceStatus.VERIFIED and not (
            self.verification_basis and self.source_reference
        ):
            raise ValueError("verified evidence requires verification basis and exact reference")
        return self


class ClaimV1(StrictModel):
    schema_version: Literal[1] = 1
    statement: BoundedText
    evidence_ids: list[Annotated[str, Field(pattern=r"^[a-z][a-z0-9_-]{0,63}$")]] = Field(
        min_length=1, max_length=50
    )


class PerspectiveV1(StrictModel):
    schema_version: Literal[1] = 1
    id: str = Field(pattern=r"^[a-z][a-z0-9_-]{0,63}$")
    title: BoundedText
    hypothesis: BoundedText
    approach: BoundedText
    differentiator: BoundedText


class FrameOutputV1(StrictModel):
    schema_version: Literal[1] = 1
    decision: BoundedText
    scope: BoundedText
    constraints: list[BoundedItem] = Field(min_length=1, max_length=50)
    success_criteria: list[BoundedItem] = Field(min_length=1, max_length=50)
    ambiguities: list[BoundedItem] = Field(min_length=1, max_length=50)
    research_questions: list[BoundedItem] = Field(min_length=1, max_length=50)


class ForkOutputV1(StrictModel):
    schema_version: Literal[1] = 1
    perspectives: list[PerspectiveV1] = Field(min_length=2, max_length=6)

    @model_validator(mode="after")
    def perspective_ids_are_unique(self) -> ForkOutputV1:
        ids = [perspective.id for perspective in self.perspectives]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate perspective IDs")
        return self


class BranchOutputV1(StrictModel):
    schema_version: Literal[1] = 1
    summary: str = Field(min_length=1, max_length=12000)
    claims: list[ClaimV1] = Field(min_length=1, max_length=50)
    supporting_evidence: list[EvidenceV1] = Field(max_length=50)
    contradicting_evidence: list[EvidenceV1] = Field(max_length=50)
    assumptions: list[BoundedItem] = Field(min_length=1, max_length=50)
    uncertainties: list[BoundedItem] = Field(min_length=1, max_length=50)
    falsifiers: list[BoundedItem] = Field(min_length=1, max_length=50)
    next_checks: list[BoundedItem] = Field(min_length=1, max_length=20)

    @model_validator(mode="after")
    def evidence_refs_resolve(self) -> BranchOutputV1:
        if any(item.relationship != "supports" for item in self.supporting_evidence):
            raise ValueError("supporting evidence must support")
        if any(item.relationship != "contradicts" for item in self.contradicting_evidence):
            raise ValueError("contradicting evidence must contradict")
        evidence = self.supporting_evidence + self.contradicting_evidence
        ids = [e.id for e in evidence]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate evidence IDs")
        available = set(ids)
        for claim in self.claims:
            if not set(claim.evidence_ids) <= available:
                raise ValueError("claim references absent evidence")
        return self


class BranchAssessmentV1(StrictModel):
    branch_id: BoundedId
    strengths: list[BoundedItem] = Field(min_length=1, max_length=50)
    weaknesses: list[BoundedItem] = Field(min_length=1, max_length=50)
    support_level: Literal["strong", "mixed", "weak"]


class Critique(StrictModel):
    agreements: list[BoundedItem] = Field(min_length=1, max_length=50)
    contradictions: list[BoundedItem] = Field(min_length=1, max_length=50)
    unsupported_claims: list[BoundedItem] = Field(min_length=1, max_length=50)
    blind_spots: list[BoundedItem] = Field(min_length=1, max_length=50)
    discriminating_evidence: list[BoundedItem] = Field(min_length=1, max_length=50)
    branch_assessments: list[BranchAssessmentV1] = Field(min_length=1, max_length=6)


class CritiqueOutputV1(Critique):
    schema_version: Literal[1] = 1
    consumed_branch_ids: list[BoundedId] = Field(min_length=1, max_length=6)

    @model_validator(mode="after")
    def unique_branch_references(self) -> CritiqueOutputV1:
        assessment_ids = [item.branch_id for item in self.branch_assessments]
        if len(assessment_ids) != len(set(assessment_ids)):
            raise ValueError("duplicate branch assessment")
        if len(self.consumed_branch_ids) != len(set(self.consumed_branch_ids)):
            raise ValueError("duplicate consumed branch ID")
        return self


class AlternativeV1(StrictModel):
    title: BoundedText
    description: BoundedText
    tradeoffs: list[BoundedItem] = Field(min_length=1, max_length=50)


class EvidenceLedgerItemV1(StrictModel):
    evidence_id: BoundedId
    branch_id: BoundedId
    statement: VerbatimText
    verification_status: EvidenceStatus
    provenance: BoundedText


MAX_SYNTHESIS_EVIDENCE_ITEMS = 50


class DecisionContent(StrictModel):
    disposition: Disposition
    recommendation: str = Field(min_length=1, max_length=12000)
    rationale: str = Field(min_length=1, max_length=12000)
    ranked_alternatives: list[AlternativeV1] = Field(min_length=1, max_length=50)
    disagreements: list[BoundedItem] = Field(min_length=1, max_length=50)
    uncertainties: list[BoundedItem] = Field(min_length=1, max_length=50)
    falsifiers: list[BoundedItem] = Field(min_length=1, max_length=50)
    next_actions: list[BoundedItem] = Field(min_length=1, max_length=20)


class SynthesisOutputV1(DecisionContent):
    schema_version: Literal[1] = 1
    evidence_ledger: list[EvidenceLedgerItemV1] = Field(
        min_length=1, max_length=MAX_SYNTHESIS_EVIDENCE_ITEMS
    )
    source_attempt_id: BoundedId
    consumed_branch_ids: list[BoundedId] = Field(min_length=1, max_length=6)
    consumed_critique_id: BoundedId


class BranchInputV1(StrictModel):
    branch_id: BoundedId
    output: BranchOutputV1


class FailedBranchV1(StrictModel):
    branch_id: BoundedId
    error: BoundedText


# Strict, phase-specific provider inputs. These models are validated before the backend sees data.
class FrameInputV1(StrictModel):
    question: str = Field(min_length=10, max_length=10000)
    context: str = Field(default="", max_length=100000)
    domain: Literal["generic", "coding", "trading"]
    guidance: BoundedText
    safety: BoundedText
    strategy: str = Field(default="orthogonal", min_length=1, max_length=128)
    validation_feedback: str | None = Field(default=None, min_length=1, max_length=4000)


class ForkInputV1(StrictModel):
    frame: FrameOutputV1
    branch_count: int = Field(ge=2, le=6)
    domain: Literal["generic", "coding", "trading"]
    strategy: str = Field(min_length=1, max_length=128)
    fallbacks: list[PerspectiveV1] = Field(min_length=2, max_length=6)
    validation_feedback: str | None = Field(default=None, min_length=1, max_length=4000)


class RolloutInputV1(StrictModel):
    frame: FrameOutputV1
    perspective: PerspectiveV1
    context: str = Field(default="", max_length=100000)
    domain_guidance: BoundedText
    safety: BoundedText
    validation_feedback: str | None = Field(default=None, min_length=1, max_length=4000)


class CritiqueInputV1(StrictModel):
    successful_branches: list[BranchInputV1] = Field(min_length=1, max_length=6)
    successful_branch_ids: list[BoundedId] = Field(min_length=1, max_length=6)
    failed_branches: list[FailedBranchV1] = Field(max_length=6)
    validation_feedback: str | None = Field(default=None, min_length=1, max_length=4000)


class SynthesisInputV1(StrictModel):
    frame: FrameOutputV1
    successful_branches: list[BranchInputV1] = Field(min_length=1, max_length=6)
    failed_branches: list[FailedBranchV1] = Field(max_length=6)
    critique: CritiqueOutputV1
    critique_id: BoundedId
    successful_branch_ids: list[BoundedId] = Field(min_length=1, max_length=6)
    validation_feedback: str | None = Field(default=None, min_length=1, max_length=4000)


Phase = Literal["frame", "fork", "rollout", "critique", "synthesis"]
PhaseInput = FrameInputV1 | ForkInputV1 | RolloutInputV1 | CritiqueInputV1 | SynthesisInputV1
_PHASE_INPUTS: dict[str, type[StrictModel]] = {
    "frame": FrameInputV1,
    "fork": ForkInputV1,
    "rollout": RolloutInputV1,
    "critique": CritiqueInputV1,
    "synthesis": SynthesisInputV1,
}


class BackendRequestV1(StrictModel):
    schema_version: Literal[1] = 1
    phase: Phase
    job_id: str
    attempt_id: str
    branch_id: str | None = None
    prompt_version: BoundedId
    input: PhaseInput
    expected_output_schema: BoundedId
    deadline: datetime
    correlation_id: str

    @model_validator(mode="before")
    @classmethod
    def validate_phase_input(cls, values: Any) -> Any:
        if isinstance(values, dict) and isinstance(values.get("phase"), str):
            phase = values["phase"]
            model = _PHASE_INPUTS.get(phase)
            if model is not None:
                values = dict(values)
                values["input"] = model.model_validate(values.get("input", {}))
        return values


class Source(StrictModel):
    """A caller-supplied excerpt. References are labels and are never dereferenced."""

    id: str = Field(pattern=r"^[a-z][a-z0-9_-]{0,63}$")
    text: Annotated[str, StringConstraints(strip_whitespace=False, min_length=1, max_length=24000)]
    reference: str | None = Field(default=None, min_length=1, max_length=512)

    @model_validator(mode="after")
    def nonblank(self) -> Source:
        if not self.text.strip():
            raise ValueError("empty source")
        return self


class Revisit(StrictModel):
    sources: list[Source] = Field(min_length=1, max_length=12)


class ResearchInput(StrictModel):
    question: str = Field(min_length=10, max_length=10000)
    context: str | None = Field(default=None, max_length=100000)
    domain: Literal["generic", "coding", "trading"] = "generic"
    strategy: str = Field(default="orthogonal", min_length=1, max_length=128)
    branch_count: int = Field(default=3, ge=2, le=6)
    deadline_seconds: int | None = Field(default=None, ge=30, le=7200)
    deadline: datetime | None = None
    # Absent extensions retain the original request shape, including the idempotency digest.
    sources: list[Source] = Field(
        default_factory=list, max_length=12, exclude_if=lambda value: not value
    )

    def shared_context(self) -> str:
        if not self.sources:
            return self.context or ""
        return json.dumps(
            {
                "context": self.context or "",
                "excerpts": [
                    {"id": f"source:{s.id}", "reference": s.reference, "text": s.text}
                    for s in self.sources
                ],
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )

    @model_validator(mode="after")
    def bounded_shared_context(self) -> ResearchInput:
        if len({s.id for s in self.sources}) != len(self.sources):
            raise ValueError("duplicate source ID")
        if len(self.shared_context()) > 100000:
            raise ValueError("shared context exceeds 100000 characters")
        return self


class ResearchRequest(ResearchInput):
    # Only a server-constructed reassessment may name its predecessor.
    parent_job_id: BoundedId | None = Field(default=None, exclude_if=lambda value: value is None)


class ErrorBody(StrictModel):
    code: str
    message: str
    details: dict[str, JsonValue] = Field(default_factory=dict)


class JobResource(StrictModel):
    job_id: str
    state: JobState
    created_at: datetime
    url: str


class JobList(StrictModel):
    items: list[JobResource]
    next_cursor: str | None = None


class TerminalErrorV1(StrictModel):
    code: str = Field(min_length=1, max_length=128)
    message: str = Field(min_length=1, max_length=4000)
    details: dict[str, JsonValue] = Field(default_factory=dict)


class ResearchBranchV1(StrictModel):
    branch_id: BoundedId
    state: Literal["succeeded", "failed"]
    output: BranchOutputV1 | None = None
    error: str | None = Field(default=None, max_length=4000)


class TransitionRecordV1(StrictModel):
    id: int = Field(ge=1)
    job_id: BoundedId
    attempt_id: BoundedId | None = None
    from_state: JobState | None = None
    to_state: JobState
    at: datetime
    reason: str | None = Field(default=None, max_length=4000)
    correlation_id: str | None = Field(default=None, max_length=128)


class AttemptRecordV1(StrictModel):
    attempt_id: BoundedId
    job_id: BoundedId
    number: int = Field(ge=1)
    state: Literal["active", "terminal", "abandoned"]
    started_at: datetime
    ended_at: datetime | None = None
    outcome: str | None = Field(default=None, max_length=128)
    recovery_reason: str | None = Field(default=None, max_length=4000)
    backend: str = Field(min_length=1, max_length=128)
    model: str = Field(min_length=1, max_length=256)


class PhaseProgressV1(StrictModel):
    phase: Phase
    branch_id: BoundedId | None = None
    substate: ProgressSubstate
    route: Literal["primary", "fallback", "single"] | None = None
    backend: str | None = Field(default=None, max_length=128)
    model: str | None = Field(default=None, max_length=256)
    elapsed_seconds: float | None = Field(default=None, ge=0)
    timeout_remaining_seconds: float | None = None
    calls_used: int = Field(ge=0, le=3)
    budget_remaining: int = Field(ge=0, le=3)


class ResearchProgressV1(StrictModel):
    observed_at: datetime
    evidence_watermark: int = Field(ge=0)
    derived: Literal[True] = True
    as_of: datetime
    classification: ProgressClassification
    substate: ProgressSubstate
    planned: int = Field(ge=0)
    active: int = Field(ge=0)
    succeeded: int = Field(ge=0)
    failed: int = Field(ge=0)
    queued: int = Field(ge=0)
    last_progress_at: datetime
    phases: list[PhaseProgressV1] = Field(default_factory=list)


class AdmissionFailureV1(StrictModel):
    phase: Phase
    branch_id: BoundedId | None = None
    retry_index: int = Field(ge=0)
    reason: Literal["SOFT_DEADLINE_REACHED", "DEADLINE_EXCEEDED"]
    wait_seconds: float = Field(ge=0)
    admission_deadline: datetime
    execution_deadline: datetime
    provider_started: Literal[False] = False


class PartialResearchV1(StrictModel):
    schema_version: Literal[1] = 1
    reason: Literal["SOFT_DEADLINE_REACHED"]
    generated_at: datetime
    successful_branch_ids: list[BoundedId] = Field(default_factory=list, max_length=6)
    failed_branch_ids: list[BoundedId] = Field(default_factory=list, max_length=6)
    skipped_branch_ids: list[BoundedId] = Field(default_factory=list, max_length=6)
    skipped_phases: list[Phase] = Field(default_factory=list, max_length=5)


class ResearchDiagnosticsV1(StrictModel):
    job_id: str
    attempt_id: str | None = None
    admission_failures: list[AdmissionFailureV1] = Field(default_factory=list, max_length=24)


class ResearchDetail(StrictModel):
    job_id: str
    state: JobState
    request: ResearchRequest
    created_at: datetime
    updated_at: datetime
    attempt_id: str | None = None
    attempt_number: int | None = None
    branches: list[ResearchBranchV1] = Field(default_factory=list)
    perspectives: list[PerspectiveV1] = Field(default_factory=list)
    frame: FrameOutputV1 | None = None
    critique: CritiqueOutputV1 | None = None
    critique_id: BoundedId | None = None
    synthesis: SynthesisOutputV1 | None = None
    terminal_error: TerminalErrorV1 | None = None
    attempts: list[AttemptRecordV1] = Field(default_factory=list)
    transitions: list[TransitionRecordV1] = Field(default_factory=list)
    completion_status: Literal["complete", "partial"] | None = None
    partial: PartialResearchV1 | None = None
    progress: ResearchProgressV1 | None = None
