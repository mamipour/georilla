"""Experiment effect, its interval and the verdict.

The effect on a metric is the mean, over Questions, of the treatment mean minus
the baseline mean. The interval is a 95% percentile bootstrap that resamples
Questions and, within each, the runs of both conditions. In simulation with no
true effect it returns a verdict other than "inconclusive" in under 5% of
Experiments at five Questions and five runs (see tests/test_stats.py).
"""
from __future__ import annotations

import random
from dataclasses import dataclass

MIN_QUESTIONS = 5
RESAMPLES = 2000
LEVEL = 0.95


@dataclass(frozen=True)
class Effect:
    baseline: float
    treatment: float
    difference: float
    low: float | None
    high: float | None
    verdict: str            # supported | inconclusive | not_supported | no_verdict
    reason: str = ""


def _mean(values: list[float]) -> float:
    return sum(values) / len(values)


def effect(
    questions: list[tuple[list[float], list[float]]], *, runs_required: int, seed: int = 0,
) -> Effect:
    """`questions` holds, per Question, the baseline values and the treatment values."""
    usable = [(b, t) for b, t in questions if b and t]
    if not usable:
        reason = "missing_runs" if any(b or t for b, t in questions) else "no_runs"
        return Effect(0.0, 0.0, 0.0, None, None, "no_verdict", reason)
    baseline = _mean([_mean(b) for b, _ in usable])
    treatment = _mean([_mean(t) for _, t in usable])
    difference = _mean([_mean(t) - _mean(b) for b, t in usable])

    complete = len(usable) == len(questions) and all(
        len(b) >= runs_required and len(t) >= runs_required for b, t in usable
    )
    if not complete:
        return Effect(baseline, treatment, difference, None, None, "no_verdict", "missing_runs")

    low, high = _bootstrap(usable, seed)
    if len(usable) < MIN_QUESTIONS:
        return Effect(baseline, treatment, difference, low, high, "no_verdict", "too_few_questions")
    if low > 0:
        verdict = "supported"
    elif high < 0:
        verdict = "not_supported"
    else:
        verdict = "inconclusive"
    return Effect(baseline, treatment, difference, low, high, verdict)


def _bootstrap(questions: list[tuple[list[float], list[float]]], seed: int) -> tuple[float, float]:
    rng = random.Random(seed)
    count = len(questions)
    draws: list[float] = []
    for _ in range(RESAMPLES):
        total = 0.0
        for _ in range(count):
            b, t = questions[rng.randrange(count)]
            total += _mean(rng.choices(t, k=len(t))) - _mean(rng.choices(b, k=len(b)))
        draws.append(total / count)
    draws.sort()
    tail = (1 - LEVEL) / 2
    low = draws[int(tail * RESAMPLES)]
    high = draws[min(RESAMPLES - 1, int((1 - tail) * RESAMPLES))]
    return low, high
