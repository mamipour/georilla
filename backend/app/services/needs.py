"""Which Need a Question expresses, when nothing says so yet.

A Question joins a Pathway through its Need. One written for a Need has it. One read off
the site or typed by a person does not, and until it has one no Pathway can rest on it.

A model proposes the Need for those: in Discover, in the run that writes them, and for the
ones already stored, in a job a person starts. A proposal is kept apart from the Need itself
and builds no Pathway until a person accepts it. Where the model finds no Need that fits,
that is stored too, so the same Question is not sent again.

The closest Needs by meaning are also offered, with no model call. On stored data that
measure put the right Need first about half the time and in the first three nine times in
ten, so it orders a list for a person and decides nothing.
"""
from __future__ import annotations

import logging
import math
import uuid
from functools import lru_cache

import numpy as np
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.adapters import engine as engines
from backend.app.adapters.engine import EngineError, cost_of
from backend.app.bridge import graph
from backend.app.db import session_scope
from backend.app.discover import generate
from backend.app.discover.generate import GenerationError
from backend.app.discover.searches import offered
from backend.app.models import Job, Need, Project, Question
from backend.app.services import embeddings
from backend.app.services.ownership import owned_project

logger = logging.getLogger(__name__)

KIND = "need_match"
BATCH = 40              # questions per model call
CLOSEST = 3             # needs offered first in a list
# How a Question came to its Need, or to none: see Question.need_basis.
SUGGESTED, NO_FIT, NONE = "suggested", "no_fit", "none"


def live_needs(db: Session, project_id: uuid.UUID) -> list[Need]:
    return list(db.scalars(select(Need).where(Need.project_id == project_id, Need.archived_at.is_(None))
                           .order_by(Need.created_at, Need.id)))


def without_need(db: Session, project_id: uuid.UUID, statuses: tuple[str, ...] = ("accepted",)) -> list[Question]:
    """The Questions no Pathway can rest on: no Need of their own and none to inherit.

    Everything that counts or lists such Questions reads them here.
    """
    questions = list(db.scalars(select(Question).where(
        Question.project_id == project_id, Question.status.in_({*statuses, "accepted"}), Question.archived_at.is_(None), offered(),
    ).order_by(Question.created_at, Question.id)))
    with_need = graph._needs_of_questions(questions)
    return [q for q in questions if q.id not in with_need and q.status in statuses]


def undecided(question: Question) -> bool:
    """Nobody has looked yet: no proposal, and no word that no Need fits."""
    return question.need_id is None and question.suggested_need_id is None and question.need_basis is None


def waiting_for_a_person(db: Session, project_id: uuid.UUID) -> int:
    """Accepted Questions in no Pathway that a person has not said express no Need. None
    while the project has no Needs at all: there is nothing to choose from yet."""
    if not db.scalar(select(func.count(Need.id)).where(Need.project_id == project_id, Need.archived_at.is_(None))):
        return 0
    return sum(1 for q in without_need(db, project_id) if q.need_basis != NONE)


# ── closest by meaning, with no model call ────────────────────────────────────

@lru_cache(maxsize=4096)
def _vector(text: str) -> tuple[float, ...]:
    return tuple(embeddings.embed(text))


def closest(needs: list[Need], vector: list[float] | None, text: str = "") -> list[str]:
    """The ids of the Needs nearest in meaning to a Question, nearest first."""
    if not needs or (vector is None and not text.strip()):
        return []
    try:
        asked = np.asarray(vector if vector is not None else _vector(text), dtype=np.float32)
        scores = np.stack([np.asarray(_vector(need.text), dtype=np.float32) for need in needs]) @ asked
    except HTTPException:       # the embedding model is not installed: the list keeps its own order
        return []
    return [str(needs[index].id) for index in np.argsort(-scores)[:CLOSEST]]


def closest_for_text(db: Session, user, project_id: uuid.UUID, text: str) -> list[str]:
    owned_project(db, project_id, user)
    return closest(live_needs(db, project_id), None, " ".join(text.split())[:500])


# ── a person's decisions ──────────────────────────────────────────────────────

def confirm(db: Session, question: Question) -> bool:
    """Make a proposed Need the Question's own. Called when a person accepts it."""
    if question.need_id is not None or question.suggested_need_id is None:
        return False
    need = db.get(Need, question.suggested_need_id)
    question.suggested_need_id = None
    if need is None or need.archived_at is not None:
        return False
    question.need_id, question.need_basis = need.id, SUGGESTED
    return True


def accept(db: Session, user, project_id: uuid.UUID, question_ids: list[uuid.UUID] | None) -> dict:
    """Accept the Needs proposed for accepted Questions: the ones named, or all of them."""
    owned_project(db, project_id, user)
    rows = [q for q in without_need(db, project_id) if q.suggested_need_id is not None
            and (question_ids is None or q.id in set(question_ids))]
    accepted = sum(1 for row in rows if confirm(db, row))
    db.flush()
    return {"accepted": accepted}


# ── the job that proposes Needs for stored Questions ──────────────────────────

def _job(db: Session, project_id: uuid.UUID) -> dict | None:
    job = db.scalar(select(Job).where(Job.kind == KIND, Job.project_id == project_id).order_by(Job.created_at.desc(), Job.id).limit(1))
    if job is None:
        return None
    return {"id": str(job.id), "status": job.status, "error": job.error, "result": job.result, "created_at": job.created_at}


def _waiting(db: Session, project_id: uuid.UUID) -> list[Question]:
    """Questions to send to the model: accepted ones and the candidates Discover still offers."""
    return [q for q in without_need(db, project_id, ("accepted", "candidate")) if undecided(q)]


def status(db: Session, project_id: uuid.UUID) -> dict:
    """What proposing would do, shown before it starts: how many Questions, in how many model calls."""
    waiting = len(_waiting(db, project_id))
    needs = db.scalar(select(func.count(Need.id)).where(Need.project_id == project_id, Need.archived_at.is_(None))) or 0
    return {
        "waiting": waiting if needs else 0, "model_calls": math.ceil(waiting / BATCH) if needs else 0,
        "model": generate.model(), "model_configured": engines.configured(), "job": _job(db, project_id),
    }


def start(db: Session, user, project_id: uuid.UUID) -> dict:
    project = owned_project(db, project_id, user)
    if not engines.configured():
        raise HTTPException(409, "model_not_configured")
    if not status(db, project.id)["waiting"]:
        raise HTTPException(409, "nothing_to_match")
    if db.scalar(select(Job.id).where(Job.kind == KIND, Job.project_id == project.id, Job.status.in_(("queued", "running")))):
        raise HTTPException(409, "match_running")
    db.add(Job(kind=KIND, status="queued", owner_id=user.id, project_id=project.id, payload={}))
    db.flush()
    return status(db, project.id)


def claim() -> uuid.UUID | None:
    with session_scope() as db:
        job = db.scalar(select(Job).where(Job.status == "queued", Job.kind == KIND)
                        .order_by(Job.created_at, Job.id).with_for_update(skip_locked=True).limit(1))
        if job is None:
            return None
        job.status = "running"
        return job.id


def process_one() -> str | None:
    job_id = claim()
    if job_id is None:
        return None
    outcome = run(job_id)
    logger.info("need match job %s → %s", job_id, outcome, extra={"job_id": str(job_id), "status": outcome})
    return outcome


def _finish(job_id: uuid.UUID, outcome: str, result: dict, error: str | None = None) -> str:
    with session_scope() as db:
        job = db.get(Job, job_id)
        if job is not None:
            job.status, job.error, job.result = outcome, error, result
    return outcome


def store(db: Session, question_id: uuid.UUID, need_id: uuid.UUID | None) -> bool:
    """Keep what the model said about one Question, unless something was said about it meanwhile."""
    row = db.get(Question, question_id)
    if row is None or not undecided(row):
        return False
    if need_id is None:
        row.need_basis = NO_FIT
    else:
        row.suggested_need_id = need_id
    return True


def run(job_id: uuid.UUID) -> str:
    with session_scope() as db:
        job = db.get(Job, job_id)
        if job is None:
            return "failed"
        project = db.get(Project, job.project_id)
        project_id, name = project.id, project.name
        needs = [(need.id, need.text) for need in live_needs(db, project_id)]
        waiting = [(q.id, q.text) for q in _waiting(db, project_id)]
    usage: dict[str, int] = {}
    result: dict = {"model": generate.model(), "model_calls": 0, "questions": len(waiting), "suggested": 0, "no_fit": 0,
                    "usage": None, "cost": None}

    def spent() -> dict:
        result["usage"] = usage or None
        result["cost"] = cost_of(result["model"], usage) if usage else None
        return result

    try:
        if not engines.configured():
            raise EngineError("model_not_configured")
        engine = engines.get_engine()
        for start_at in range(0, len(waiting) if needs else 0, BATCH):
            batch = waiting[start_at:start_at + BATCH]
            result["model_calls"] += 1
            try:
                found = generate.match_needs(engine, name, [text for _, text in batch], [text for _, text in needs], usage)
            except GenerationError:
                continue                    # a reply that cannot be read leaves its Questions for another time
            with session_scope() as db:
                for position, need in found.items():
                    if store(db, batch[position][0], needs[need][0] if need is not None else None):
                        result["suggested" if need is not None else "no_fit"] += 1
    except EngineError as exc:
        logger.warning("need match job %s: provider failed: %s", job_id, exc)
        return _finish(job_id, "failed", spent(), error=exc.category)
    except Exception:
        logger.exception("need match job %s failed", job_id)
        return _finish(job_id, "failed", spent(), error="job_error")
    return _finish(job_id, "done", spent())
