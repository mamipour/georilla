"""Questions and Experiments."""

import uuid

from fastapi import APIRouter

from backend.app.api.deps import DB, AuthedUser, CurrentUser
from backend.app.models import Experiment, Question
from backend.app.schemas import (
    Deleted,
    ExperimentIn,
    ExperimentOut,
    ExperimentPatch,
    ExperimentStopIn,
    QuestionIn,
    QuestionOut,
    QuestionPatch,
)
from backend.app.services import discover
from backend.app.services import experiments as svc
from backend.app.services.ownership import owned_experiment

router = APIRouter(tags=["experiments"])


def _question(db, q: Question) -> QuestionOut:
    return QuestionOut(**discover.describe(db, [q])[0])


def _experiment(db, e: Experiment, *, with_result: bool = False, change: dict | None = None) -> ExperimentOut:
    return ExperimentOut(
        change=change if change is not None else svc.change_counts(db, [e])[e.id],
        id=e.id, project_id=e.project_id, name=e.name, hypothesis=e.hypothesis, status=e.status,
        stop_reason=e.stop_reason, baseline_world_id=e.baseline_world_id,
        treatment_world_id=e.treatment_world_id, question_ids=[uuid.UUID(q) for q in e.question_ids],
        target_pages=list(e.target_pages or []), pathway_id=e.pathway_id, n=e.n, model=e.model, effort=e.effort,
        verdict=e.verdict, judged_on=svc.judged_on(db, e), pages_on_both_sides=svc.pages_on_both_sides(db, e),
        progress=svc.progress(db, e),
        result=svc.current_result(db, e) if with_result else None,
        created_at=e.created_at, started_at=e.started_at, finished_at=e.finished_at,
    )


# ── Questions ─────────────────────────────────────────────────────────────────

@router.get("/projects/{project_id}/questions")
def list_questions(project_id: uuid.UUID, user: CurrentUser, db: DB) -> dict[str, list[QuestionOut]]:
    rows = svc.list_questions(db, user, project_id)
    return {"questions": [QuestionOut(**row) for row in discover.describe(db, rows)]}


@router.get("/projects/{project_id}/questions/removed")
def list_removed_questions(project_id: uuid.UUID, user: CurrentUser, db: DB) -> dict[str, list[QuestionOut]]:
    rows = svc.list_removed_questions(db, user, project_id)
    return {"questions": [QuestionOut(**row) for row in discover.describe(db, rows)]}


@router.post("/questions/{question_id}/restore")
def restore_question(question_id: uuid.UUID, user: AuthedUser, db: DB) -> QuestionOut:
    return _question(db, svc.restore_question(db, user, question_id))


@router.post("/projects/{project_id}/questions", status_code=201)
def create_question(project_id: uuid.UUID, body: QuestionIn, user: AuthedUser, db: DB) -> QuestionOut:
    return _question(db, svc.create_question(db, user, project_id, body.text, body.tags, body.need_id))


@router.patch("/questions/{question_id}")
def update_question(question_id: uuid.UUID, body: QuestionPatch, user: AuthedUser, db: DB) -> QuestionOut:
    patch = body.model_dump(exclude_unset=True)
    if "need_id" in patch:
        from backend.app.services import bridge

        bridge.assign_need(db, user, question_id, patch.pop("need_id"))
    return _question(db, svc.update_question(db, user, question_id, patch))


@router.delete("/questions/{question_id}")
def archive_question(question_id: uuid.UUID, user: AuthedUser, db: DB) -> Deleted:
    return Deleted(id=svc.archive_question(db, user, question_id))


@router.get("/projects/{project_id}/run-estimate")
def run_estimate(project_id: uuid.UUID, model: str, user: CurrentUser, db: DB) -> dict:
    """Average tokens per completed run on this model, and cost per run when a price is set."""
    return svc.run_estimate(db, user, project_id, model)


# ── Experiments ───────────────────────────────────────────────────────────────

@router.get("/projects/{project_id}/experiments")
def list_experiments(project_id: uuid.UUID, user: CurrentUser, db: DB) -> dict[str, list[ExperimentOut]]:
    rows = svc.list_experiments(db, user, project_id)
    counts = svc.change_counts(db, rows)
    return {"experiments": [_experiment(db, e, change=counts[e.id]) for e in rows]}


@router.post("/projects/{project_id}/experiments", status_code=201)
def create_experiment(project_id: uuid.UUID, body: ExperimentIn, user: AuthedUser, db: DB) -> ExperimentOut:
    """Save a draft. Nothing runs until it is started."""
    return _experiment(db, svc.create_experiment(db, user, project_id, body.model_dump()))


@router.get("/experiments/{experiment_id}")
def get_experiment(experiment_id: uuid.UUID, user: CurrentUser, db: DB) -> ExperimentOut:
    """The Experiment with its result: stored once finished, live and partial while running."""
    return _experiment(db, owned_experiment(db, experiment_id, user), with_result=True)


@router.patch("/experiments/{experiment_id}")
def update_experiment(experiment_id: uuid.UUID, body: ExperimentPatch, user: AuthedUser, db: DB) -> ExperimentOut:
    return _experiment(db, svc.update_experiment(db, user, experiment_id, body.model_dump(exclude_unset=True)))


@router.delete("/experiments/{experiment_id}")
def delete_draft(experiment_id: uuid.UUID, user: AuthedUser, db: DB) -> Deleted:
    """Delete a draft. A started Experiment is kept for the record."""
    return Deleted(id=svc.delete_draft(db, user, experiment_id))


@router.post("/experiments/{experiment_id}/start", status_code=202)
def start_experiment(experiment_id: uuid.UUID, user: AuthedUser, db: DB) -> ExperimentOut:
    """Record each world's live rules and queue every run."""
    return _experiment(db, svc.start(db, user, experiment_id))


@router.post("/experiments/{experiment_id}/stop", status_code=202)
def stop_experiment(experiment_id: uuid.UUID, body: ExperimentStopIn, user: AuthedUser, db: DB) -> ExperimentOut:
    return _experiment(db, svc.stop(db, user, experiment_id, body.reason), with_result=True)
