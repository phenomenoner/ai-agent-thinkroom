"""Projection shared by the provider pipeline and caller-supplied research."""

from __future__ import annotations

from hashlib import sha256
from typing import Any

from .schemas import (
    MAX_SYNTHESIS_EVIDENCE_ITEMS,
    BranchOutputV1,
    EvidenceLedgerItemV1,
    EvidenceV1,
    Source,
)


def ledger_for(
    successful: list[tuple[str, BranchOutputV1]], uncertainties: list[str]
) -> tuple[list[EvidenceLedgerItemV1], list[str]]:
    """Round-robin the projection so a verbose branch cannot displace its peers."""
    rows = [(bid, b.supporting_evidence + b.contradicting_evidence) for bid, b in successful]
    total = sum(len(items) for _, items in rows)
    ledger: list[EvidenceLedgerItemV1] = []
    for index in range(max((len(items) for _, items in rows), default=0)):
        for bid, items in rows:
            if index >= len(items):
                continue
            item = items[index]
            ledger.append(
                EvidenceLedgerItemV1(
                    evidence_id=item.id,
                    branch_id=bid,
                    statement=item.statement,
                    verification_status=item.verification_status,
                    provenance=f"branch artifact {bid} evidence {item.id}",
                )
            )
            if len(ledger) == MAX_SYNTHESIS_EVIDENCE_ITEMS:
                break
        if len(ledger) == MAX_SYNTHESIS_EVIDENCE_ITEMS:
            break
    if total > len(ledger):
        note = (
            f"Evidence ledger projects {len(ledger)} of {total} persisted branch "
            "evidence items; consult branch artifacts for the complete evidence set."
        )
        uncertainties = [*uncertainties[:49], note]
    return ledger, uncertainties


def source_digest(source: Source) -> str:
    return sha256(source.text.encode("utf-8")).hexdigest()


def citation(evidence: EvidenceV1, sources: dict[str, Source]) -> dict[str, Any]:
    """Describe textual attribution without altering the verification decision."""
    ref = evidence.source_reference or ""
    if not ref.startswith("source:"):
        return {"match": "unlinked"}
    key = ref.removeprefix("source:")
    source = sources.get(key)
    if source is None:
        return {"match": "missing", "source_id": key}
    start = source.text.find(evidence.statement)
    record = {"source_id": key, "reference": source.reference, "sha256": source_digest(source)}
    if start < 0:
        return {**record, "match": "mismatch"}
    return {**record, "match": "exact", "start": start, "end": start + len(evidence.statement)}
