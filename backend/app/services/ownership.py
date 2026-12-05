"""Load ORM rows while verifying the caller owns them.

Every function raises HTTPException(404) when not found (or soft-deleted,
unless `include_archived=True`) and HTTPException(403) when the row exists
but belongs to a different user.
"""
from __future__ import annotations

import uuid

from fastapi import HTTPException
from sqlalchemy.orm import Session

from backend.app.models import Conversation, Experiment, Project, Question, Run, User, World


def owned_project(
    db: Session, project_id: uuid.UUID, user: User, *, include_archived: bool = False,
) -> Project:
    row = db.get(Project, project_id)
    if row is None or (row.archived_at is not None and not include_archived):
        raise HTTPException(404, "not_found")
    if row.owner_id != user.id:
        raise HTTPException(403, "forbidden")
    return row


def owned_world(
    db: Session, world_id: uuid.UUID, user: User, *, include_archived: bool = False,
) -> World:
    row = db.get(World, world_id)
    if row is None or (row.archived_at is not None and not include_archived):
        raise HTTPException(404, "not_found")
    owned_project(db, row.project_id, user)   # checks ownership transitively
    return row


def owned_conversation(
    db: Session, conversation_id: uuid.UUID, user: User, *, include_archived: bool = False,
) -> Conversation:
    row = db.get(Conversation, conversation_id)
    if row is None or (row.archived_at is not None and not include_archived):
        raise HTTPException(404, "not_found")
    owned_project(db, row.project_id, user)
    return row


def owned_run(db: Session, run_id: uuid.UUID, user: User) -> Run:
    """Runs stay reachable even when their conversation is archived — baselines
    and comparisons must keep resolving."""
    row = db.get(Run, run_id)
    if row is None:
        raise HTTPException(404, "not_found")
    owned_conversation(db, row.conversation_id, user, include_archived=True)
    return row


def owned_question(db: Session, question_id: uuid.UUID, user: User) -> Question:
    row = db.get(Question, question_id)
    if row is None or row.archived_at is not None:
        raise HTTPException(404, "not_found")
    owned_project(db, row.project_id, user)
    return row


def owned_experiment(db: Session, experiment_id: uuid.UUID, user: User) -> Experiment:
    row = db.get(Experiment, experiment_id)
    if row is None:
        raise HTTPException(404, "not_found")
    owned_project(db, row.project_id, user)
    return row
