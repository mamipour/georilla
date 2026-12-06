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


# ── Change over time ──────────────────────────────────────────────────────────

Days = dict[str, list[float]]       # day (ISO date) → the values of the answers made that day


def change(
    questions: list[tuple[Days, Days]], *, min_runs: int, min_days: int, seed: int = 0,
) -> Effect:
    """The change in a metric between two windows of live answers.

    `questions` holds, per Question, its answers before and after, grouped by the day they
    were made. The statistic is the same as an Experiment's: the mean over Questions of the
    later mean minus the earlier mean.

    The interval is not the Experiment's. Answers made on the same day read the same index,
    so they rise and fall together, and resampling single answers gives an interval that is
    too narrow: with no true change it returned a verdict in up to 16% of simulated cases.
    Whole days are resampled instead, the same days for every Question, together with the
    Questions. That kept it under 3% (tests/test_stats.py).

    The verdict is "no_verdict" with a reason when a window is too thin to judge:
    no_answers, too_few_answers, too_few_days or too_few_questions.
    """
    counts = [(sum(map(len, b.values())), sum(map(len, a.values()))) for b, a in questions]
    if not questions or not any(b or a for b, a in counts):
        return Effect(0.0, 0.0, 0.0, None, None, "no_verdict", "no_answers")
    usable = [(b, a) for (b, a), (nb, na) in zip(questions, counts, strict=True) if nb and na]
    if not usable:
        return Effect(0.0, 0.0, 0.0, None, None, "no_verdict", "too_few_answers")

    def pooled(days: Days) -> list[float]:
        return [value for values in days.values() for value in values]

    before = _mean([_mean(pooled(b)) for b, _ in usable])
    after = _mean([_mean(pooled(a)) for _, a in usable])
    difference = _mean([_mean(pooled(a)) - _mean(pooled(b)) for b, a in usable])
    if len(usable) < len(questions) or any(nb < min_runs or na < min_runs for nb, na in counts):
        return Effect(before, after, difference, None, None, "no_verdict", "too_few_answers")
    before_days = sorted({day for b, _ in usable for day in b})
    after_days = sorted({day for _, a in usable for day in a})
    if len(before_days) < min_days or len(after_days) < min_days:
        return Effect(before, after, difference, None, None, "no_verdict", "too_few_days")

    low, high = _bootstrap_days(usable, before_days, after_days, seed)
    if len(usable) < MIN_QUESTIONS:
        return Effect(before, after, difference, low, high, "no_verdict", "too_few_questions")
    verdict = "supported" if low > 0 else "not_supported" if high < 0 else "inconclusive"
    return Effect(before, after, difference, low, high, verdict)


def _bootstrap_days(
    questions: list[tuple[Days, Days]], before_days: list[str], after_days: list[str], seed: int,
) -> tuple[float, float]:
    rng = random.Random(seed)
    count = len(questions)
    draws: list[float] = []
    for _ in range(RESAMPLES):
        earlier = rng.choices(before_days, k=len(before_days))
        later = rng.choices(after_days, k=len(after_days))
        total, used = 0.0, 0
        for _ in range(count):
            b, a = questions[rng.randrange(count)]
            was = [value for day in earlier for value in b.get(day, ())]
            now = [value for day in later for value in a.get(day, ())]
            if was and now:         # a Question with no answer on any of the days drawn sits this draw out
                total += _mean(now) - _mean(was)
                used += 1
        if used:
            draws.append(total / used)
    if not draws:
        return 0.0, 0.0
    draws.sort()
    tail = (1 - LEVEL) / 2
    return draws[int(tail * len(draws))], draws[min(len(draws) - 1, int((1 - tail) * len(draws)))]
