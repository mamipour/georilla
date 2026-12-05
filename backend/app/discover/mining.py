"""Mining: every search a real engine issued becomes a candidate Question.

Each stored search is looked at once. It is linked to the Question it repeats
(most often the very Question that was asked, put in fewer words) or, when the
project has nothing like it, to a new candidate whose parent is the Question
that was being answered.
No model is called.
"""
from __future__ import annotations

import logging
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.db import session_scope
from backend.app.discover import directness as rule
from backend.app.discover.similar import QuestionIndex, lock_project, ordered_times
from backend.app.models import Conversation, Project, Question, Run, RunQuery

logger = logging.getLogger(__name__)

MAX_QUERY_LENGTH = 300      # longer than any search an engine issues; guards the Question list


def _unmined(project_id: uuid.UUID):
    return (
        select(RunQuery, Run.question_id)
        .join(Run, Run.id == RunQuery.run_id)
        .join(Conversation, Conversation.id == Run.conversation_id)
        .where(
            Conversation.project_id == project_id, Run.mode == "native", Run.status == "completed",
            Run.question_id.is_not(None), RunQuery.question_id.is_(None),
        )
    )


def unmined_count(db: Session, project_id: uuid.UUID) -> int:
    return db.scalar(select(func.count()).select_from(_unmined(project_id).subquery())) or 0


def mine_project(db: Session, project_id: uuid.UUID) -> dict:
    """Look at every stored search not yet mined. Safe to call again: it then finds nothing."""
    project = db.get(Project, project_id)
    if project is None or not unmined_count(db, project_id):
        return {"searches": 0, "candidates": 0}
    # Read what is unmined only once this transaction holds the project: whatever another
    # worker was mining is committed by then, and is no longer in the list.
    lock_project(db, project_id)
    rows = db.execute(_unmined(project_id).order_by(Run.created_at, Run.id, RunQuery.position)).all()
    if not rows:
        return {"searches": 0, "candidates": 0}
    index = QuestionIndex(db, project_id)
    brand, terms = rule.brand_names(project), rule.offering_terms(db, project_id)
    created, times = 0, ordered_times()
    for query, parent_id in rows:
        text = " ".join(query.query.split())[:MAX_QUERY_LENGTH]
        if not text:
            query.question_id = parent_id       # nothing to propose; counted as the Question asked
            continue
        match, vector = index.match(text)
        if match is None:
            match = index.rewords(vector, parent_id)        # the Question asked, in the engine's words
        if match is None:
            match = Question(
                project_id=project_id, text=text, origin="mined", status="candidate",
                parent_question_id=parent_id, embedding=vector, directness=rule.directness(text, brand, terms),
                created_at=next(times),
            )
            db.add(match)
            db.flush()
            index.add(match)
            created += 1
        query.question_id = match.id
    db.flush()
    return {"searches": len(rows), "candidates": created}


def mine_after_run(project_id: uuid.UUID) -> None:
    """Called by the worker after an observation. A failure here never fails the observation."""
    try:
        with session_scope() as db:
            found = mine_project(db, project_id)
        if found["candidates"]:
            logger.info("mined %d candidate question(s) from %d search(es)", found["candidates"], found["searches"],
                        extra={"project_id": str(project_id)})
    except Exception:
        logger.exception("mining failed for project %s", project_id)
