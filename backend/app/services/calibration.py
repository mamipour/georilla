"""The same-world check of the interval method.

An Experiment whose baseline and treatment are the same world has no true
effect, so any verdict other than "inconclusive" is a false alarm. This check
pools the runs of such an Experiment per Question, splits each pool at random
into two sets many times, and counts how often the interval method raises one.
The phase 1 gate: every Question has at least twenty runs in the one world (a
same-world Experiment with ten runs per side), and at most two of twenty
splits raise a false alarm.
"""
from __future__ import annotations

import random
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.measure import stats
from backend.app.models import Experiment, Run

ALLOWED_FALSE_ALARMS = 2
MIN_POOL = 20


class CalibrationError(ValueError):
    pass


def same_world_check(
    db: Session, experiment_id: uuid.UUID, *,
    runs_per_side: int = 5, splits: int = 20, min_pool: int = MIN_POOL, seed: int = 0,
) -> dict:
    experiment = db.get(Experiment, experiment_id)
    if experiment is None:
        raise CalibrationError("no such experiment")
    if experiment.baseline_world_id != experiment.treatment_world_id:
        raise CalibrationError("the experiment must use the same world on both sides")
    if experiment.status != "finished":
        raise CalibrationError("the experiment has not finished")

    pools: dict[str, list[float]] = {q: [] for q in experiment.question_ids}
    for run in db.scalars(select(Run).where(Run.experiment_id == experiment.id, Run.status == "completed")):
        if run.metrics is not None and str(run.question_id) in pools:
            pools[str(run.question_id)].append(float(run.metrics.get("visibility_share") or 0.0))
    needed = max(min_pool, 2 * runs_per_side)
    short = [q for q, values in pools.items() if len(values) < needed]
    if short:
        raise CalibrationError(
            f"{len(short)} question(s) have fewer than {needed} completed runs; "
            f"run the same-world experiment with at least {(needed + 1) // 2} runs per world"
        )
    if len(pools) < stats.MIN_QUESTIONS:
        raise CalibrationError(f"the check needs at least {stats.MIN_QUESTIONS} questions")

    rng = random.Random(seed)
    verdicts: list[str] = []
    for index in range(splits):
        halves = []
        for values in pools.values():
            drawn = rng.sample(values, 2 * runs_per_side)
            halves.append((drawn[:runs_per_side], drawn[runs_per_side:]))
        verdicts.append(stats.effect(halves, runs_required=runs_per_side, seed=seed + index).verdict)
    false_alarms = sum(verdict != "inconclusive" for verdict in verdicts)
    return {
        "splits": splits, "false_alarms": false_alarms, "allowed": ALLOWED_FALSE_ALARMS,
        "passed": false_alarms <= ALLOWED_FALSE_ALARMS, "questions": len(pools),
        "runs_per_question": min(len(values) for values in pools.values()),
    }
