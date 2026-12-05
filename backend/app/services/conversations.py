"""Conversation, message, branch, and run management."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.models import (
    Conversation,
    Message,
    Run,
    RunEvent,
    SubmissionKey,
    WorldEffect,
)
from backend.app.services.ownership import owned_conversation, owned_project, owned_run, owned_world

TERMINAL = frozenset({
    "completed", "incomplete", "cancelled", "failed", "interrupted",
    "refused", "round_budget_exhausted", "tool_budget_exhausted",
})


# ── Conversations ─────────────────────────────────────────────────────────────

def list_conversations(db: Session, user, project_id: uuid.UUID) -> list[Conversation]:
    owned_project(db, project_id, user)
    return list(db.scalars(
        select(Conversation)
        .where(Conversation.project_id == project_id, Conversation.archived_at.is_(None))
        .order_by(Conversation.created_at.desc())
    ))


def create_conversation(
    db: Session, user,
    project_id: uuid.UUID, world_id: uuid.UUID,
    title: str, model: str, effort: str,
) -> Conversation:
    owned_project(db, project_id, user)
    world = owned_world(db, world_id, user)
    if world.project_id != project_id:
        raise HTTPException(422, "world_not_in_project")
    row = Conversation(
        project_id=project_id, world_id=world_id,
        title=title, model=model, effort=effort,
    )
    db.add(row)
    db.flush()
    return row


def get_conversation(db: Session, user, conversation_id: uuid.UUID) -> Conversation:
    return owned_conversation(db, conversation_id, user)


def update_conversation(db: Session, user, conversation_id: uuid.UUID, patch: dict) -> Conversation:
    conv = owned_conversation(db, conversation_id, user)
    for field in ("title", "model", "effort"):
        if patch.get(field) is not None:
            setattr(conv, field, patch[field])
    db.flush()
    return conv


def archive_conversation(db: Session, user, conversation_id: uuid.UUID) -> uuid.UUID:
    """Soft-delete. Messages/runs/events stay so baseline_run_id keeps resolving."""
    conv = owned_conversation(db, conversation_id, user)
    conv.archived_at = datetime.now(UTC)
    db.flush()
    return conv.id


# ── Messages ──────────────────────────────────────────────────────────────────

def list_messages(
    db: Session, user, conversation_id: uuid.UUID, after: int, limit: int,
) -> tuple[list[Message], int | None]:
    owned_conversation(db, conversation_id, user)
    rows = list(db.scalars(
        select(Message)
        .where(Message.conversation_id == conversation_id, Message.ordinal > after)
        .order_by(Message.ordinal)
        .limit(limit)
    ))
    next_cursor: int | None = rows[-1].ordinal if len(rows) == limit else None
    return rows, next_cursor


def submit_message(
    db: Session, user,
    conversation_id: uuid.UUID,
    content: str, origin: str,
    idempotency_key: uuid.UUID,
    revision: int = 0,  # kept for API compat, no longer enforced
) -> Run:
    """Insert a user Message and queue a Run. Replaying the same key returns the same Run."""
    conv = owned_conversation(db, conversation_id, user)

    # ── Idempotency ──────────────────────────────────────────────────────────
    existing = db.scalar(
        select(SubmissionKey).where(
            SubmissionKey.user_id == user.id,
            SubmissionKey.key == idempotency_key,
        )
    )
    if existing is not None:
        if existing.conversation_id != conv.id:
            raise HTTPException(409, "idempotency_conflict")
        run = db.get(Run, existing.run_id) if existing.run_id else None
        if run is not None:
            return run

    # ── Active run guard ──────────────────────────────────────────────────────
    active = db.scalar(
        select(Run).where(
            Run.conversation_id == conv.id,
            Run.status.not_in(TERMINAL),
        )
    )
    if active is not None:
        raise HTTPException(409, "run_active")

    # ── Insert message ────────────────────────────────────────────────────────
    current_count = db.scalar(
        select(func.count(Message.id)).where(Message.conversation_id == conv.id)
    ) or 0
    ordinal = current_count + 1
    msg = Message(
        conversation_id=conv.id,
        ordinal=ordinal,
        role=origin,
        content=content,
    )
    db.add(msg)
    db.flush()

    # ── Queue run ─────────────────────────────────────────────────────────────
    run = Run(
        conversation_id=conv.id,
        status="queued",
        mode="instrumented",
        config={"question": content, "model": conv.model, "effort": conv.effort},
    )
    db.add(run)
    db.flush()

    msg.run_id = run.id

    # ── Assistant placeholder ─────────────────────────────────────────────────
    # The runner fills in content; the placeholder lets the UI show the pending state.
    db.add(Message(
        conversation_id=conv.id,
        ordinal=ordinal + 1,
        role="assistant",
        content="",
        run_id=run.id,
    ))

    # ── Record idempotency key ────────────────────────────────────────────────
    db.add(SubmissionKey(
        user_id=user.id,
        conversation_id=conv.id,
        key=idempotency_key,
        run_id=run.id,
    ))
    db.flush()

    return run


def create_branch(
    db: Session, user,
    conversation_id: uuid.UUID, message_id: uuid.UUID,
    title: str | None, model: str | None, effort: str | None,
) -> Conversation:
    """Fork the conversation at a given message, copying history up to that point."""
    conv = owned_conversation(db, conversation_id, user)

    pivot = db.scalar(
        select(Message).where(
            Message.id == message_id,
            Message.conversation_id == conv.id,
        )
    )
    if pivot is None:
        raise HTTPException(404, "message_not_found")

    new_conv = Conversation(
        project_id=conv.project_id,
        world_id=conv.world_id,
        parent_conversation_id=conv.id,
        branch_message_id=pivot.id,
        title=title or f"Branch of {conv.title}",
        model=model or conv.model,
        effort=effort or conv.effort,
    )
    db.add(new_conv)
    db.flush()

    messages = list(db.scalars(
        select(Message)
        .where(Message.conversation_id == conv.id, Message.ordinal <= pivot.ordinal)
        .order_by(Message.ordinal)
    ))
    for m in messages:
        db.add(Message(
            conversation_id=new_conv.id,
            ordinal=m.ordinal,
            role=m.role,
            content=m.content,
        ))
    db.flush()

    return new_conv


# ── Runs ──────────────────────────────────────────────────────────────────────

def create_run(
    db: Session, user,
    conversation_id: uuid.UUID,
    question: str,
    model: str | None,
    mode: str | None,
    objective: dict | None,
    baseline_run_id: uuid.UUID | None,
) -> Run:
    conv = owned_conversation(db, conversation_id, user)
    run = Run(
        conversation_id=conv.id,
        status="queued",
        mode=mode or "instrumented",
        config={"question": question, "model": model or conv.model, "effort": conv.effort},
        objective=objective,
        baseline_run_id=baseline_run_id,
    )
    db.add(run)
    db.flush()
    return run


def cancel_run(db: Session, user, run_id: uuid.UUID) -> dict:
    run = owned_run(db, run_id, user)
    if run.status in TERMINAL:
        raise HTTPException(409, "already_terminal")
    run.status = "cancelled"
    db.flush()
    return {"id": str(run.id), "status": "cancelled"}


def latest_runs(db: Session, conversation_ids: list[uuid.UUID]) -> dict[uuid.UUID, Run]:
    """Return the most recent Run for each conversation id (single query)."""
    from sqlalchemy import func as sqlfunc
    sub = (
        select(Run.conversation_id, sqlfunc.max(Run.created_at).label("max_created"))
        .where(Run.conversation_id.in_(conversation_ids))
        .group_by(Run.conversation_id)
        .subquery()
    )
    rows = db.scalars(
        select(Run).join(
            sub,
            (Run.conversation_id == sub.c.conversation_id) & (Run.created_at == sub.c.max_created),
        )
    ).all()
    return {r.conversation_id: r for r in rows}


def last_sequence(db: Session, run_id: uuid.UUID) -> int:
    """Highest RunEvent.sequence for this run, or 0 if none yet."""
    return db.scalar(
        select(func.max(RunEvent.sequence)).where(RunEvent.run_id == run_id)
    ) or 0


def list_effects(db: Session, user, run_id: uuid.UUID) -> list[WorldEffect]:
    owned_run(db, run_id, user)
    return list(db.scalars(
        select(WorldEffect)
        .where(WorldEffect.run_id == run_id)
        .order_by(WorldEffect.created_at)
    ))
