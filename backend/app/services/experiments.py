"""Questions and Experiments.

An Experiment runs the same Questions N times in a baseline world and a
treatment world. Starting it records which rules are live in each world and
queues one single-turn system conversation per run, so no run sees another's
history. When the last run settles the result is computed and stored.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.adapters import engine as engine_adapter
from backend.app.config import settings
from backend.app.db import session_scope
from backend.app.measure import stats
from backend.app.models import (
    Conversation,
    Experiment,
    ExperimentSearchPin,
    ListingOverride,
    Message,
    MockPage,
    PagePatch,
    Project,
    QueryInjection,
    Question,
    Run,
    WorldEffect,
)
from backend.app.services.ownership import (
    owned_experiment,
    owned_project,
    owned_question,
    owned_world,
)

FINAL = frozenset({
    "completed", "failed", "cancelled", "incomplete", "interrupted",
    "refused", "round_budget_exhausted", "tool_budget_exhausted",
})
CONDITIONS = ("baseline", "treatment")
METRICS = ("visibility_share", "citation_rate", "mention_rate")
MAX_N = 20
MAX_QUESTION_LENGTH = 2000
_RULE_MODELS = {
    "injections": QueryInjection, "overrides": ListingOverride,
    "page_patches": PagePatch, "mock_pages": MockPage,
}


# ── Questions ─────────────────────────────────────────────────────────────────

def list_questions(db: Session, user, project_id: uuid.UUID) -> list[Question]:
    """The project's accepted Questions. Candidates and rejected ones are Discover's to show."""
    owned_project(db, project_id, user)
    return list(db.scalars(
        select(Question)
        .where(Question.project_id == project_id, Question.archived_at.is_(None), Question.status == "accepted")
        .order_by(Question.created_at, Question.id)
    ))


def list_removed_questions(db: Session, user, project_id: uuid.UUID) -> list[Question]:
    """Accepted Questions that were removed, the last removed first."""
    owned_project(db, project_id, user)
    return list(db.scalars(
        select(Question)
        .where(Question.project_id == project_id, Question.archived_at.is_not(None), Question.status == "accepted")
        .order_by(Question.archived_at.desc(), Question.id)
    ))


def restore_question(db: Session, user, question_id: uuid.UUID) -> Question:
    """Put a removed Question back, with the answers it already has. Refused when the same
    words were added again in the meantime."""
    row = db.get(Question, question_id)
    if row is None:
        raise HTTPException(404, "not_found")
    owned_project(db, row.project_id, user)
    if row.archived_at is None:
        return row
    if db.scalar(select(Question.id).where(
        Question.project_id == row.project_id, Question.archived_at.is_(None), Question.status == "accepted",
        func.lower(Question.text) == row.text.lower(),
    ).limit(1)):
        raise HTTPException(409, "question_exists")
    row.archived_at = None
    db.flush()
    return row


def _clean_text(text: str) -> str:
    text = " ".join(text.split())
    if not text:
        raise HTTPException(422, "question_text_required")
    if len(text) > MAX_QUESTION_LENGTH:
        raise HTTPException(422, "question_text_too_long")
    return text


def create_question(
    db: Session, user, project_id: uuid.UUID, text: str, tags: list[str], origin: str = "manual",
    parent_question_id: uuid.UUID | None = None,
) -> Question:
    """Add an accepted Question. Text that is already a candidate or was rejected is
    accepted in place, so the same Question never exists twice with different statuses.
    A search added from a Question's answers keeps that Question as its parent, which is
    how it comes to share the parent's Need."""
    from backend.app.discover import directness as rule
    from backend.app.discover.searches import searched_for

    project = owned_project(db, project_id, user)
    # A search kept from an answer is kept without the engine's "site:" operators and quotes.
    text = _clean_text(searched_for(text) if origin == "mined" else text)
    parent = None
    if origin == "mined" and parent_question_id is not None:
        parent = db.get(Question, parent_question_id)
        if parent is None or parent.project_id != project_id:
            raise HTTPException(422, "question_not_in_project")
    same = list(db.scalars(select(Question).where(
        Question.project_id == project_id, Question.archived_at.is_(None), func.lower(Question.text) == text.lower(),
    ).order_by(Question.created_at, Question.id)))
    waiting = next((q for q in same if q.status != "accepted"), None)
    if any(q.status == "accepted" for q in same) and origin == "mined":
        raise HTTPException(409, "question_exists")
    if waiting is not None and not any(q.status == "accepted" for q in same):
        waiting.status, waiting.reviewed_at = "accepted", datetime.now(UTC)
        waiting.tags = tags or waiting.tags
        if parent is not None and waiting.parent_question_id is None and waiting.id != parent.id:
            waiting.parent_question_id = parent.id
        db.flush()
        return waiting
    row = Question(
        project_id=project_id, text=text, origin=origin, status="accepted", tags=tags,
        parent_question_id=parent.id if parent is not None else None,
        directness=rule.directness(text, rule.brand_names(project), rule.offering_terms(db, project_id)),
    )
    db.add(row)
    db.flush()
    return row


def update_question(db: Session, user, question_id: uuid.UUID, patch: dict) -> Question:
    from backend.app.discover import directness as rule

    row = owned_question(db, question_id, user)
    if patch.get("text") is not None and _clean_text(patch["text"]) != row.text:
        project = db.get(Project, row.project_id)
        row.text = _clean_text(patch["text"])
        row.embedding = None        # recomputed the next time Discover compares questions
        row.directness = rule.directness(row.text, rule.brand_names(project), rule.offering_terms(db, project.id))
    if patch.get("tags") is not None:
        row.tags = patch["tags"]
    db.flush()
    return row


def archive_question(db: Session, user, question_id: uuid.UUID) -> uuid.UUID:
    row = owned_question(db, question_id, user)
    row.archived_at = datetime.now(UTC)
    db.flush()
    return row.id


def run_estimate(db: Session, user, project_id: uuid.UUID, model: str) -> dict:
    """Average token use of this project's completed runs on a model, and the
    cost per run when a price is configured for it."""
    owned_project(db, project_id, user)
    usages = [
        usage for usage in db.scalars(
            select(Run.usage)
            .join(Conversation, Conversation.id == Run.conversation_id)
            .where(
                Conversation.project_id == project_id, Run.status == "completed",
                Run.usage.is_not(None), Run.config["model"].astext == model,
            )
            .order_by(Run.created_at.desc()).limit(200)
        ) if usage
    ]
    if not usages:
        return {"runs_sampled": 0, "prompt_tokens": None, "completion_tokens": None, "cost_per_run": None}
    average = {
        key: sum(int(u.get(key) or 0) for u in usages) / len(usages)
        for key in ("prompt_tokens", "completion_tokens")
    }
    return {
        "runs_sampled": len(usages),
        "prompt_tokens": round(average["prompt_tokens"]),
        "completion_tokens": round(average["completion_tokens"]),
        "cost_per_run": engine_adapter.cost_of(model, {k: round(v) for k, v in average.items()}),
    }


# ── Experiments: drafting ─────────────────────────────────────────────────────

def list_experiments(db: Session, user, project_id: uuid.UUID) -> list[Experiment]:
    owned_project(db, project_id, user)
    return list(db.scalars(
        select(Experiment).where(Experiment.project_id == project_id).order_by(Experiment.created_at.desc())
    ))


def _validate(db: Session, user, project_id: uuid.UUID, fields: dict) -> dict:
    """Check a draft's fields and return them cleaned."""
    name = " ".join(str(fields["name"]).split())
    if not name:
        raise HTTPException(422, "experiment_name_required")
    for key in ("baseline_world_id", "treatment_world_id"):
        if owned_world(db, fields[key], user).project_id != project_id:
            raise HTTPException(422, "world_not_in_project")
    question_ids = list(dict.fromkeys(fields["question_ids"]))
    if not question_ids:
        raise HTTPException(422, "questions_required")
    for question_id in question_ids:
        question = owned_question(db, question_id, user)
        if question.project_id != project_id:
            raise HTTPException(422, "question_not_in_project")
        if question.status != "accepted":
            raise HTTPException(422, "question_not_accepted")
    n = int(fields["n"])
    if not 1 <= n <= MAX_N:
        raise HTTPException(422, "n_out_of_range")
    if fields["model"] not in settings.models:
        raise HTTPException(422, "model_not_allowed")
    if fields["effort"] not in settings.efforts:
        raise HTTPException(422, "effort_not_allowed")
    if len(question_ids) * len(CONDITIONS) * n > settings.experiment_max_runs:
        raise HTTPException(422, "too_many_runs")
    if fields.get("pathway_id") is not None:
        from backend.app.models import Pathway

        pathway = db.get(Pathway, fields["pathway_id"])
        if pathway is None or pathway.project_id != project_id:
            raise HTTPException(422, "pathway_not_in_project")
    return {
        **fields, "name": name[:200], "question_ids": [str(q) for q in question_ids], "n": n,
        "target_pages": [str(u).strip() for u in fields.get("target_pages", []) if str(u).strip()],
    }


def create_experiment(db: Session, user, project_id: uuid.UUID, fields: dict) -> Experiment:
    owned_project(db, project_id, user)
    row = Experiment(project_id=project_id, status="draft", **_validate(db, user, project_id, fields))
    db.add(row)
    db.flush()
    return row


def update_experiment(db: Session, user, experiment_id: uuid.UUID, patch: dict) -> Experiment:
    row = owned_experiment(db, experiment_id, user)
    if row.status != "draft":
        raise HTTPException(409, "experiment_not_draft")
    current = {
        "name": row.name, "hypothesis": row.hypothesis, "baseline_world_id": row.baseline_world_id,
        "treatment_world_id": row.treatment_world_id,
        "question_ids": [uuid.UUID(q) for q in row.question_ids], "target_pages": row.target_pages,
        "n": row.n, "model": row.model, "effort": row.effort, "pathway_id": row.pathway_id,
    }
    current.update({k: v for k, v in patch.items() if v is not None})
    for key, value in _validate(db, user, row.project_id, current).items():
        setattr(row, key, value)
    db.flush()
    return row


def delete_draft(db: Session, user, experiment_id: uuid.UUID) -> uuid.UUID:
    row = owned_experiment(db, experiment_id, user)
    if row.status != "draft":
        raise HTTPException(409, "experiment_not_draft")
    db.delete(row)
    db.flush()
    return experiment_id


# ── Experiments: running ──────────────────────────────────────────────────────

def _live_rule_ids(db: Session, world_id: uuid.UUID) -> dict[str, list[str]]:
    return {
        key: [
            str(rule_id) for rule_id in db.scalars(
                select(model.id).where(model.world_id == world_id, model.retired_at.is_(None))
                .order_by(model.created_at, model.id)
            )
        ]
        for key, model in _RULE_MODELS.items()
    }


def start(db: Session, user, experiment_id: uuid.UUID) -> Experiment:
    row = owned_experiment(db, experiment_id, user)
    if row.status != "draft":
        raise HTTPException(409, "experiment_not_draft")
    if not engine_adapter.configured():
        raise HTTPException(409, "model_provider_not_configured")
    worlds = {"baseline": row.baseline_world_id, "treatment": row.treatment_world_id}
    questions = [owned_question(db, uuid.UUID(q), user) for q in row.question_ids]

    row.rule_ids = {condition: _live_rule_ids(db, world_id) for condition, world_id in worlds.items()}
    row.status = "running"
    row.started_at = datetime.now(UTC)

    for question in questions:
        for repetition in range(1, row.n + 1):
            for condition in CONDITIONS:
                conversation = Conversation(
                    project_id=row.project_id, world_id=worlds[condition], kind="system",
                    title=f"{row.name} · {condition} {repetition}"[:200], model=row.model, effort=row.effort,
                )
                db.add(conversation)
                db.flush()
                run = Run(
                    conversation_id=conversation.id, status="queued", mode="instrumented",
                    config={"question": question.text, "model": row.model, "effort": row.effort},
                    question_id=question.id, experiment_id=row.id, condition=condition, repetition=repetition,
                )
                db.add(run)
                db.flush()
                db.add(Message(conversation_id=conversation.id, ordinal=1, role="user",
                               content=question.text, run_id=run.id))
                db.add(Message(conversation_id=conversation.id, ordinal=2, role="assistant",
                               content="", run_id=run.id))
    db.flush()
    return row


def stop(db: Session, user, experiment_id: uuid.UUID, reason: str) -> Experiment:
    row = owned_experiment(db, experiment_id, user)
    if row.status != "running":
        raise HTTPException(409, "experiment_not_running")
    for run in db.scalars(select(Run).where(Run.experiment_id == row.id, Run.status.not_in(FINAL))):
        run.status = "cancelled"
    row.status = "stopped"
    row.stop_reason = " ".join(reason.split())[:500] or "Stopped by the user"
    row.finished_at = datetime.now(UTC)
    db.flush()
    row.result = compute_result(db, row)
    row.verdict = None
    return row


def on_run_settled(experiment_id: uuid.UUID) -> None:
    """Called by the worker after each of an Experiment's runs reaches a final
    status. Finishes the Experiment once none of its runs is still active."""
    with session_scope() as db:
        row = db.get(Experiment, experiment_id, with_for_update=True)
        if row is None or row.status != "running":
            return
        active = db.scalar(
            select(func.count(Run.id)).where(Run.experiment_id == row.id, Run.status.not_in(FINAL))
        ) or 0
        if active:
            return
        row.result = compute_result(db, row)
        row.verdict = row.result["metrics"]["visibility_share"]["verdict"]
        row.status = "finished"
        row.finished_at = datetime.now(UTC)


def change_counts(db: Session, rows: list[Experiment]) -> dict[uuid.UUID, dict[str, int]]:
    """Per experiment, the treatment's rules by kind: the ones recorded when it started, or the
    live ones while it is still a draft. All zero when both sides use the same world."""
    from backend.app.services import worlds

    empty = dict.fromkeys(_RULE_MODELS, 0)
    drafts = [row.treatment_world_id for row in rows if not row.rule_ids]
    live = worlds.rule_counts(db, list(set(drafts)))
    out = {}
    for row in rows:
        if row.treatment_world_id == row.baseline_world_id:
            out[row.id] = dict(empty)
        elif row.rule_ids:
            recorded = row.rule_ids.get("treatment") or {}
            out[row.id] = {kind: len(recorded.get(kind) or []) for kind in _RULE_MODELS}
        else:
            out[row.id] = live[row.treatment_world_id]
    return out


# ── Experiments: results ──────────────────────────────────────────────────────

def progress(db: Session, row: Experiment) -> dict:
    counts = dict(db.execute(
        select(Run.status, func.count(Run.id)).where(Run.experiment_id == row.id).group_by(Run.status)
    ).all())
    total = sum(counts.values())
    completed = counts.get("completed", 0)
    active = sum(count for status, count in counts.items() if status not in FINAL)
    return {
        "total": total, "completed": completed, "active": active,
        "not_completed": total - completed - active,
        "expected": len(row.question_ids) * len(CONDITIONS) * row.n,
    }


def _value(metric: str, metrics: dict) -> float:
    if metric == "visibility_share":
        return float(metrics.get("visibility_share") or 0.0)
    if metric == "citation_rate":
        return 1.0 if metrics.get("cited") else 0.0
    return 1.0 if metrics.get("mentioned") else 0.0


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def compute_result(db: Session, row: Experiment) -> dict:
    runs = list(db.scalars(select(Run).where(Run.experiment_id == row.id)))
    completed = [run for run in runs if run.status == "completed" and run.metrics is not None]
    texts = dict(db.execute(
        select(Question.id, Question.text).where(Question.id.in_([uuid.UUID(q) for q in row.question_ids]))
    ).all())

    cells: dict[tuple[str, str], list[Run]] = {}
    for run in completed:
        cells.setdefault((str(run.question_id), run.condition or ""), []).append(run)

    metrics: dict[str, dict] = {}
    for metric in METRICS:
        per_question = [
            (
                [_value(metric, r.metrics) for r in cells.get((q, "baseline"), [])],
                [_value(metric, r.metrics) for r in cells.get((q, "treatment"), [])],
            )
            for q in row.question_ids
        ]
        found = stats.effect(per_question, runs_required=row.n, seed=row.id.int % (2**32))
        metrics[metric] = {
            "baseline": found.baseline, "treatment": found.treatment, "difference": found.difference,
            "low": found.low, "high": found.high, "verdict": found.verdict, "reason": found.reason,
        }

    questions = []
    for q in row.question_ids:
        entry: dict = {"question_id": q, "text": texts.get(uuid.UUID(q), "")}
        for condition in CONDITIONS:
            group = sorted(cells.get((q, condition), []), key=lambda r: r.repetition or 0)
            entry[condition] = {
                "runs": len(group),
                "run_ids": [str(r.id) for r in group],
                "conversation_ids": [str(r.conversation_id) for r in group],
                "values": [_value("visibility_share", r.metrics) for r in group],
                **{metric: _mean([_value(metric, r.metrics) for r in group]) for metric in METRICS},
            }
        b, t = entry["baseline"]["visibility_share"], entry["treatment"]["visibility_share"]
        entry["difference"] = (t - b) if b is not None and t is not None else None
        questions.append(entry)

    treatment_runs = [r for r in completed if r.condition == "treatment"]
    fired = set(db.scalars(
        select(WorldEffect.run_id).where(WorldEffect.run_id.in_([r.id for r in treatment_runs])).distinct()
    )) if treatment_runs else set()
    priced = [float(r.cost) for r in runs if r.cost is not None]
    return {
        "metrics": metrics,
        "questions": questions,
        "runs": progress(db, row),
        "checks": {
            "pinned_queries": db.scalar(
                select(func.count(ExperimentSearchPin.id)).where(ExperimentSearchPin.experiment_id == row.id)
            ) or 0,
            "treatment_runs": len(treatment_runs),
            "treatment_runs_with_rule": len(fired),
            "failed_steps": sum(int((r.metrics or {}).get("failed_steps") or 0) for r in runs),
            "effort_ignored_runs": sum(1 for r in runs if (r.metrics or {}).get("effort_ignored")),
        },
        "tokens": {
            "prompt": sum(int((r.usage or {}).get("prompt_tokens") or 0) for r in runs),
            "completion": sum(int((r.usage or {}).get("completion_tokens") or 0) for r in runs),
        },
        "cost": sum(priced) if priced else None,
    }


def current_result(db: Session, row: Experiment) -> dict | None:
    """The stored result once finished or stopped; a live partial result while running."""
    if row.status == "running":
        return compute_result(db, row)
    return row.result
