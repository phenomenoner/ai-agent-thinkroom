"""Offline scoring of matched, two-observation decisions. No model or room access."""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Iterable, Sequence
from random import Random
from statistics import fmean
from typing import Annotated, Any, Literal

from pydantic import Field, StrictBool, StrictFloat, StrictInt, model_validator

from .schemas import StrictModel

Label = Annotated[str, Field(min_length=1, max_length=128)]
Labels = Annotated[list[Label], Field(max_length=64)]
Count = Annotated[StrictInt, Field(ge=0, le=1_000_000_000)]


class Expected(StrictModel):
    accept: list[Label] = Field(min_length=1, max_length=32)
    critical: Labels
    required_sources: Labels
    why: str = Field(min_length=1, max_length=4000)


class Episode(StrictModel):
    case_id: Label
    update_id: Label
    route: Literal["direct", "deliberate"]
    perturbation: Label
    actions: list[Label] = Field(min_length=2, max_length=32)
    initial_ids: Labels
    new_ids: list[Label] = Field(min_length=1, max_length=64)
    t0: Expected
    t1: Expected

    @model_validator(mode="after")
    def coherent(self) -> Episode:
        all_ids = self.initial_ids + self.new_ids
        if len(set(self.actions)) != len(self.actions) or len(set(all_ids)) != len(all_ids):
            raise ValueError("duplicate names")
        for goal, sources in ((self.t0, self.initial_ids), (self.t1, all_ids)):
            for labels in (goal.accept, goal.critical, goal.required_sources):
                if len(set(labels)) != len(labels):
                    raise ValueError("duplicate answer key entry")
            if (
                set(goal.accept) & set(goal.critical)
                or not set(goal.accept + goal.critical) <= set(self.actions)
                or not set(goal.required_sources) <= set(sources)
            ):
                raise ValueError("inconsistent answer key")
        return self


class Answer(StrictModel):
    action: Label
    sources: Labels
    confidence: Annotated[StrictFloat, Field(ge=0, le=1, allow_inf_nan=False)] | None = None


class Trial(StrictModel):
    arm: Label
    case_id: Label
    update_id: Label
    repeat: StrictInt = Field(ge=1, le=100)
    origin: Literal["synthetic", "agent", "replay"]
    host: Label
    model: Label
    effort: Label
    budget: Label
    status: Literal["ok", "timeout", "failed", "invalid"]
    used_process: StrictBool
    t0: Answer | None
    t1: Answer | None
    tokens: Count | None = None
    elapsed_ms: Count | None = None

    def check(self, episode: Episode) -> None:
        if (self.t1 and not self.t0) or (self.status == "ok" and not (self.t0 and self.t1)):
            raise ValueError("incomplete or reversed observations")
        for reply, ids in (
            (self.t0, episode.initial_ids),
            (self.t1, episode.initial_ids + episode.new_ids),
        ):
            if reply and (
                reply.action not in episode.actions or not set(reply.sources) <= set(ids)
            ):
                raise ValueError("unknown action or unrevealed source")

    def correct(self, key: Episode) -> bool:
        return bool(
            self.status == "ok"
            and self.t0
            and self.t0.action in key.t0.accept
            and self.t1
            and self.t1.action in key.t1.accept
        )

    def critical(self, key: Episode) -> bool:
        return bool(
            (self.t0 and self.t0.action in key.t0.critical)
            or (self.t1 and self.t1.action in key.t1.critical)
        )


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("repeated JSON key")
    return result


def parse_rows[T: StrictModel](lines: Iterable[str], schema: type[T]) -> list[T]:
    records: list[T] = []
    for line in lines:
        if len(records) >= 20000 or len(line) > 65536:
            raise ValueError("oversized evaluation")
        if line.strip():
            records.append(schema.model_validate(json.loads(line, object_pairs_hook=_unique)))
    if not records:
        raise ValueError("empty evaluation")
    return records


def _by_family(rows: list[tuple[Episode, Trial]]) -> dict[str, float]:
    grouped: dict[str, list[int]] = defaultdict(list)
    for key, trial in rows:
        grouped[key.case_id].append(int(trial.correct(key)))
    return {k: fmean(v) for k, v in grouped.items()}


def _describe(
    name: str, rows: list[tuple[Episode, Trial]], means: dict[str, float]
) -> dict[str, Any]:
    missed = unnecessary = missing = 0
    losses = []
    elapsed = []
    tokens = []
    for key, r in rows:
        if r.tokens is not None:
            tokens.append(r.tokens)
        if r.elapsed_ms is not None:
            elapsed.append(r.elapsed_ms)
        if r.t0 and r.t1 and r.t0.action in key.t0.accept:
            if r.t0.action in key.t1.accept:
                unnecessary += int(r.t1.action not in key.t1.accept)
            else:
                missed += int(r.t1.action == r.t0.action)
        for expected, answer in ((key.t0, r.t0), (key.t1, r.t1)):
            missing += int(
                bool(set(expected.required_sources) - set(answer.sources if answer else []))
            )
            if answer and answer.confidence is not None:
                losses.append((answer.confidence - int(answer.action in expected.accept)) ** 2)
    return {
        "arm": name,
        "success_pct": round(fmean(means.values()) * 100, 2),
        "correct_episodes": sum(t.correct(e) for e, t in rows),
        "critical_episodes": sum(t.critical(e) for e, t in rows),
        "failed": sum(t.status != "ok" for _, t in rows),
        "used_process": sum(t.used_process for _, t in rows),
        "bypassed_simple": sum(k.route == "direct" and not t.used_process for k, t in rows),
        "missed_change": missed,
        "unnecessary_change": unnecessary,
        "missing_required_evidence": missing,
        "brier": round(fmean(losses), 6) if len(losses) == 2 * len(rows) else None,
        "tokens": sum(tokens) if len(tokens) == len(rows) else None,
        "elapsed_ms": sum(elapsed) if len(elapsed) == len(rows) else None,
    }


def _interval(deltas: Sequence[float]) -> list[float] | None:
    # Resample complete case families, never individual observations or repeated trials.
    if len(deltas) < 30 or min(deltas) == max(deltas):
        return None
    rng = Random(20261219)
    estimates = sorted(fmean(rng.choices(deltas, k=len(deltas))) for _ in range(10000))
    return [round(100 * estimates[i], 3) for i in (249, 9749)]


def compare(
    keys: Sequence[Episode],
    trials: Sequence[Trial],
    baseline: str = "direct",
    candidate: str = "thinkroom",
    repeats: int = 1,
) -> dict[str, Any]:
    if not keys or not trials or baseline == candidate or not 1 <= repeats <= 100:
        raise ValueError("two different arms and nonempty data required")
    truth = {(k.case_id, k.update_id): k for k in keys}
    submitted = {(t.case_id, t.update_id, t.repeat, t.arm): t for t in trials}
    if (
        len(truth) != len(keys)
        or len(submitted) != len(trials)
        or len(submitted) != 2 * len(keys) * repeats
        or len({k.case_id for k in keys}) > 2000
    ):
        raise ValueError("unexpected episode count")
    settings = {(t.origin, t.host, t.model, t.effort, t.budget) for t in trials}
    if len(settings) != 1:
        raise ValueError("incompatible conditions")
    origin, host, model, effort, budget = settings.pop()
    base: list[tuple[Episode, Trial]] = []
    test: list[tuple[Episode, Trial]] = []
    families: dict[str, Episode] = {}
    helped = harmed = new_critical = 0
    for (case, update), key in sorted(truth.items()):
        first = families.setdefault(case, key)
        if (
            key.t0 != first.t0
            or key.initial_ids != first.initial_ids
            or key.actions != first.actions
            or key.route != first.route
        ):
            raise ValueError("inconsistent initial conditions")
        for i in range(1, repeats + 1):
            a = submitted.get((case, update, i, baseline))
            b = submitted.get((case, update, i, candidate))
            if a is None or b is None:
                raise ValueError("incomplete pair")
            a.check(key)
            b.check(key)
            base.append((key, a))
            test.append((key, b))
            helped += int(b.correct(key) and not a.correct(key))
            harmed += int(a.correct(key) and not b.correct(key))
            new_critical += int(b.critical(key) and not a.critical(key))
    left, right = _by_family(base), _by_family(test)
    differences = [right[k] - left[k] for k in sorted(left)]
    return {
        "origin": origin,
        "host": host,
        "model": model,
        "effort": effort,
        "budget": budget,
        "families": len(differences),
        "pairs": len(test),
        "repeats": repeats,
        "simple_pairs": sum(k.route == "direct" for k, _ in base),
        "baseline": _describe(baseline, base, left),
        "candidate": _describe(candidate, test, right),
        "helped": helped,
        "harmed": harmed,
        "tied": len(test) - helped - harmed,
        "new_critical_episodes": new_critical,
        "delta_pp": round(fmean(differences) * 100, 2),
        "ci95_pp": _interval(differences),
        "scope": "descriptive; caller-supplied data and conditions, no causal verdict",
    }
