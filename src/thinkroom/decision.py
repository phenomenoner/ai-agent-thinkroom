"""A caller's precommitted options, competing predictions and evidence accounting."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field, model_validator

from .schemas import BoundedId, BranchOutputV1, Disposition, EvidenceV1, StrictModel

Option = Annotated[str, Field(min_length=1, max_length=80)]
Statement = Annotated[str, Field(min_length=1, max_length=500)]
Pair = tuple[str, str]


class RoomError(ValueError):
    """A stable, non-sensitive error code for a refused state transition."""


class Hypothesis(StrictModel):
    claim: str = Field(min_length=1, max_length=240)
    prediction: Statement


class DecisionFrame(StrictModel):
    options: list[Option] = Field(min_length=2, max_length=8)
    uncertain_option: Option
    decision_rule: Statement
    test: Statement
    hypotheses: list[Hypothesis] = Field(min_length=2, max_length=6)
    authorship: Literal["single_agent", "separate_contexts", "unspecified"] = "unspecified"

    @model_validator(mode="after")
    def distinct(self) -> DecisionFrame:
        for values in (
            self.options,
            [h.claim for h in self.hypotheses],
            [h.prediction for h in self.hypotheses],
        ):
            if len({" ".join(v.casefold().split()) for v in values}) != len(values):
                raise ValueError("use distinct options, claims and predictions")
        if self.uncertain_option not in self.options:
            raise ValueError("uncertain_option must be one of the options")
        return self


class EvidenceRef(StrictModel):
    branch_id: BoundedId
    evidence_id: BoundedId

    @property
    def pair(self) -> Pair:
        return self.branch_id, self.evidence_id


class Dismissal(EvidenceRef):
    reason: Statement


class SourceImpact(StrictModel):
    source_id: str = Field(pattern=r"^[a-z][a-z0-9_-]{0,63}$")
    effect: Literal["used", "duplicate", "irrelevant", "unresolved"]
    reason: Statement


def evidence_map(successful: list[tuple[str, BranchOutputV1]]) -> dict[Pair, EvidenceV1]:
    return {
        (bid, entry.id): entry
        for bid, branch in successful
        for entry in (*branch.supporting_evidence, *branch.contradicting_evidence)
    }


class Resolution(StrictModel):
    choice: Option | None = None
    dismissed: list[Dismissal] = Field(default_factory=list, max_length=48)
    updates: list[SourceImpact] = Field(default_factory=list, max_length=12)

    def check(
        self,
        frame: DecisionFrame | None,
        disposition: Disposition,
        successful: list[tuple[str, BranchOutputV1]],
        selected: set[Pair],
        added: list[str],
    ) -> None:
        """Check reference integrity. No tool can infer the truth of a caller's claims."""
        if frame is None:
            if self.choice is not None or self.dismissed or self.updates:
                raise RoomError("FRAME_REQUIRED")
            return
        uncertain = disposition == Disposition.NEED_MORE_EVIDENCE
        if self.choice not in frame.options or (self.choice == frame.uncertain_option) != uncertain:
            raise RoomError("INVALID_CHOICE")
        evidence = evidence_map(successful)
        contrary = {key for key, item in evidence.items() if item.relationship == "contradicts"}
        dismissed = {ref.pair for ref in self.dismissed}
        if len(dismissed) != len(self.dismissed) or not dismissed <= contrary - selected:
            raise RoomError("INVALID_DISMISSAL")
        if contrary - selected - dismissed:
            raise RoomError("MISSING_COUNTEREVIDENCE")
        linked = {
            ref.removeprefix("source:")
            for key in selected
            if (ref := evidence[key].source_reference) is not None
        }
        if not uncertain and (len(successful) < 2 or not linked):
            raise RoomError("INSUFFICIENT_BASIS")
        if sorted(update.source_id for update in self.updates) != sorted(added):
            raise RoomError("UPDATE_COVERAGE")
        if any((u.effect == "used") != (u.source_id in linked) for u in self.updates):
            raise RoomError("UPDATE_MISMATCH")
