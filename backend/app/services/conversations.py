"""Conversation, message, branch, and run management."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.config import settings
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
        .where(
            Conversation.project_id == project_id,
            Conversation.archived_at.is_(None),
            Conversation.kind == "explore",     # system conversations belong to Experiment runs
        )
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
    _check_model(model, effort)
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
    _check_model(patch.get("model"), patch.get("effort"))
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


def _refuse_system(conv: Conversation) -> None:
    """A conversation that holds one Experiment run is a record, not a chat."""
    if conv.kind == "system":
        raise HTTPException(409, "experiment_conversation")


def _check_model(model: str | None, effort: str | None) -> None:
    if model is not None and model not in settings.models:
        raise HTTPException(422, "model_not_allowed")
    if effort is not None and effort not in settings.efforts:
        raise HTTPException(422, "effort_not_allowed")


def _queue_turn(
    db: Session, conv: Conversation, content: str, *, role: str = "user",
    mode: str = "instrumented", model: str | None = None,
    objective: dict | None = None, baseline_run_id: uuid.UUID | None = None,
    engine_target: str | None = None,
) -> Run:
    """Add a question to a conversation and queue the run that answers it.

    Refuses while another run of the conversation is still active. Writes the
    question, the run and an empty assistant message the runner fills in.
    """
    _refuse_system(conv)
    active = db.scalar(select(Run).where(Run.conversation_id == conv.id, Run.status.not_in(TERMINAL)))
    if active is not None:
        raise HTTPException(409, "run_active")

    ordinal = (db.scalar(
        select(func.max(Message.ordinal)).where(Message.conversation_id == conv.id)
    ) or 0) + 1
    question = Message(conversation_id=conv.id, ordinal=ordinal, role=role, content=content)
    db.add(question)
    db.flush()

    run = Run(
        conversation_id=conv.id, status="queued", mode=mode,
        config={"question": content, "model": model or conv.model, "effort": conv.effort},
        objective=objective, baseline_run_id=baseline_run_id, engine_target=engine_target,
    )
    db.add(run)
    db.flush()
    question.run_id = run.id
    # The runner fills in the content; the placeholder lets the UI show the pending state.
    db.add(Message(conversation_id=conv.id, ordinal=ordinal + 1, role="assistant", content="", run_id=run.id))
    db.flush()
    return run


def submit_message(
    db: Session, user,
    conversation_id: uuid.UUID,
    content: str, origin: str,
    idempotency_key: uuid.UUID,
    revision: int = 0,  # kept for API compat, no longer enforced
) -> Run:
    """Insert a user Message and queue a Run. Replaying the same key returns the same Run."""
    conv = owned_conversation(db, conversation_id, user)

    existing = db.scalar(
        select(SubmissionKey).where(SubmissionKey.user_id == user.id, SubmissionKey.key == idempotency_key)
    )
    if existing is not None:
        if existing.conversation_id != conv.id:
            raise HTTPException(409, "idempotency_conflict")
        run = db.get(Run, existing.run_id) if existing.run_id else None
        if run is not None:
            return run

    if not content.strip():
        raise HTTPException(422, "message_required")
    run = _queue_turn(db, conv, content, role=origin)
    db.add(SubmissionKey(user_id=user.id, conversation_id=conv.id, key=idempotency_key, run_id=run.id))
    db.flush()
    return run


def create_branch(
    db: Session, user,
    conversation_id: uuid.UUID, message_id: uuid.UUID,
    title: str | None, model: str | None, effort: str | None,
) -> Conversation:
    """Fork the conversation at a given message, copying history up to that point."""
    conv = owned_conversation(db, conversation_id, user)
    _refuse_system(conv)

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
    engine_target: str | None = None,
) -> Run:
    """Queue a run directly. Same guards as a submitted message, plus a check
    that the caller owns the baseline run it compares against."""
    conv = owned_conversation(db, conversation_id, user)
    if not question.strip():
        raise HTTPException(422, "question_required")
    if mode is not None and mode not in settings.modes:
        raise HTTPException(422, "mode_not_allowed")
    _check_model(model, None)
    if baseline_run_id is not None:
        owned_run(db, baseline_run_id, user)
    if mode == "native":
        # A native run asks a real engine, which searches for itself and sees no world rules.
        from backend.app.services import observe

        engine_target = observe.default_target_for_run(engine_target)
    elif engine_target is not None:
        raise HTTPException(422, "engine_target_needs_native_mode")
    return _queue_turn(
        db, conv, question, mode=mode or "instrumented", model=model,
        objective=objective, baseline_run_id=baseline_run_id, engine_target=engine_target,
    )


def cancel_run(db: Session, user, run_id: uuid.UUID) -> dict:
    run = owned_run(db, run_id, user)
    if run.status in TERMINAL:
        raise HTTPException(409, "already_terminal")
    # A queued run has no worker to settle it, so it is final here. A running
    # run is settled by its worker, which sees this status and stops.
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
