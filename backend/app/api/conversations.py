import asyncio
import json
import uuid
from typing import Annotated

from fastapi import APIRouter, Header, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select

from backend.app.api.deps import DB, AuthedUser, CurrentUser
from backend.app.db import SessionLocal
from backend.app.models import Conversation, Message, Run, RunEvent, WorldEffect
from backend.app.schemas import (
    BranchIn,
    ConversationIn,
    ConversationOut,
    ConversationPatch,
    Deleted,
    EffectOut,
    MessageIn,
    MessageOut,
    RunIn,
    RunOut,
    RunReviewOut,
)
from backend.app.services import checks, experiments
from backend.app.services import conversations as svc
from backend.app.services import trace as trace_svc
from backend.app.services.ownership import owned_run

router = APIRouter(tags=["conversations"])

TERMINAL = frozenset({
    "completed", "incomplete", "cancelled", "failed", "interrupted",
    "refused", "round_budget_exhausted", "tool_budget_exhausted",
})


# ── Serialisers ───────────────────────────────────────────────────────────────

def _conv(c: Conversation, latest_run: Run | None = None) -> ConversationOut:
    return ConversationOut(
        id=c.id, project_id=c.project_id, world_id=c.world_id,
        parent_conversation_id=c.parent_conversation_id,
        branch_message_id=c.branch_message_id,
        kind=c.kind, experiment_id=latest_run.experiment_id if latest_run else None,
        question_id=latest_run.question_id if latest_run else None,
        engine_target=latest_run.engine_target if latest_run else None,
        title=c.title, model=c.model, effort=c.effort,
        archived_at=c.archived_at, created_at=c.created_at,
        latest_run_id=latest_run.id if latest_run else None,
        run_status=latest_run.status if latest_run else None,
    )


_ACTIVE = frozenset({"queued", "running", "cancelling"})

def _msg(m: Message, run: Run | None = None) -> MessageOut:
    if m.role == "assistant" and run is not None:
        status = "pending" if run.status in _ACTIVE else run.status
    else:
        status = "complete"
    return MessageOut(
        id=m.id, conversation_id=m.conversation_id, run_id=m.run_id,
        ordinal=m.ordinal, role=m.role, content=m.content, status=status,
        created_at=m.created_at,
    )


def _run(run: Run, db=None) -> RunOut:
    seq = 0
    if db is not None:
        seq = db.scalar(
            select(func.max(RunEvent.sequence)).where(RunEvent.run_id == run.id)
        ) or 0
    return RunOut(
        id=run.id, conversation_id=run.conversation_id,
        status=run.status, mode=run.mode,
        config=run.config or {}, objective=run.objective,
        baseline_run_id=run.baseline_run_id,
        usage=run.usage, cost=float(run.cost) if run.cost is not None else None,
        metrics=run.metrics, sources=run.citation_registry,
        experiment_id=run.experiment_id, question_id=run.question_id, condition=run.condition,
        engine_target=run.engine_target,
        error_category=run.error_category,
        last_sequence=seq, created_at=run.created_at,
    )


def _effect(e: WorldEffect) -> EffectOut:
    return EffectOut(
        id=e.id, run_id=e.run_id, kind=e.kind, rule_id=e.rule_id,
        query=e.query, url=e.url,
        similarity=e.similarity, position=e.position, created_at=e.created_at,
    )


# ── Conversations ─────────────────────────────────────────────────────────────

@router.get("/projects/{project_id}/conversations")
def list_conversations(project_id: uuid.UUID, user: CurrentUser, db: DB) -> dict:
    rows = svc.list_conversations(db, user, project_id)
    # Fetch the latest run for each conversation in one query for the working indicator.
    if rows:
        cids = [c.id for c in rows]
        latest = svc.latest_runs(db, cids)
    else:
        latest = {}
    return {"conversations": [_conv(c, latest.get(c.id)) for c in rows]}


@router.post("/projects/{project_id}/conversations", status_code=201)
def create_conversation(project_id: uuid.UUID, body: ConversationIn, user: AuthedUser, db: DB) -> ConversationOut:
    return _conv(svc.create_conversation(
        db, user, project_id, body.world_id, body.title, body.model, body.effort,
    ))


@router.get("/conversations/{conversation_id}")
def get_conversation(conversation_id: uuid.UUID, user: CurrentUser, db: DB) -> ConversationOut:
    conv = svc.get_conversation(db, user, conversation_id)
    latest = svc.latest_runs(db, [conv.id]).get(conv.id)
    return _conv(conv, latest)


@router.patch("/conversations/{conversation_id}")
def update_conversation(conversation_id: uuid.UUID, body: ConversationPatch, user: AuthedUser, db: DB) -> ConversationOut:
    return _conv(svc.update_conversation(db, user, conversation_id, body.model_dump(exclude_unset=True)))


@router.delete("/conversations/{conversation_id}")
def archive_conversation(conversation_id: uuid.UUID, user: AuthedUser, db: DB) -> Deleted:
    """Soft-delete. Runs remain reachable by id so baselines keep resolving."""
    return Deleted(id=svc.archive_conversation(db, user, conversation_id))


# ── Messages ──────────────────────────────────────────────────────────────────

@router.get("/conversations/{conversation_id}/messages")
def list_messages(
    conversation_id: uuid.UUID, user: CurrentUser, db: DB,
    after: int = Query(0, description="Return messages with ordinal > after (cursor)"),
    limit: int = Query(30, le=100),
) -> dict:
    rows, next_cursor = svc.list_messages(db, user, conversation_id, after, limit)
    # Build run lookup for status derivation (one query rather than N)
    run_ids = {m.run_id for m in rows if m.run_id}
    runs: dict[uuid.UUID, Run] = {}
    if run_ids:
        for r in db.scalars(select(Run).where(Run.id.in_(run_ids))).all():
            runs[r.id] = r
    return {"messages": [_msg(m, runs.get(m.run_id)) for m in rows], "next_cursor": next_cursor}


@router.post("/conversations/{conversation_id}/messages", status_code=202)
def submit_message(
    conversation_id: uuid.UUID,
    body: MessageIn,
    user: AuthedUser,
    db: DB,
    idempotency_key: Annotated[str | None, Header()] = None,
) -> RunOut:
    """Submit a user message and queue a run.

    ``Idempotency-Key`` (a UUID) is required: replaying the same key returns the
    original run instead of creating a duplicate message.
    """
    if not idempotency_key:
        raise HTTPException(400, "idempotency_key_required")
    try:
        key = uuid.UUID(idempotency_key)
    except ValueError as exc:
        raise HTTPException(400, "idempotency_key_invalid") from exc
    run = svc.submit_message(
        db, user, conversation_id,
        content=body.content, origin=body.origin,
        idempotency_key=key,
    )
    return _run(run, db)


@router.post("/conversations/{conversation_id}/branches", status_code=201)
def create_branch(conversation_id: uuid.UUID, body: BranchIn, user: AuthedUser, db: DB) -> ConversationOut:
    """Fork the conversation at a given message, returning the new conversation."""
    return _conv(svc.create_branch(
        db, user, conversation_id,
        message_id=body.message_id, title=body.title,
        model=body.model, effort=body.effort,
    ))


# ── Runs ──────────────────────────────────────────────────────────────────────

@router.post("/conversations/{conversation_id}/runs", status_code=202)
def create_run(conversation_id: uuid.UUID, body: RunIn, user: AuthedUser, db: DB) -> RunOut:
    """Queue a run directly — useful for re-runs and programmatic use."""
    return _run(svc.create_run(
        db, user, conversation_id,
        question=body.question, model=body.model, mode=body.mode,
        objective=body.objective, baseline_run_id=body.baseline_run_id,
        engine_target=body.engine_target,
    ), db)


@router.get("/runs/{run_id}")
def get_run(run_id: uuid.UUID, user: CurrentUser, db: DB) -> RunOut:
    return _run(owned_run(db, run_id, user), db)


@router.get("/runs/{run_id}/events")
async def stream_events(
    request: Request,
    run_id: uuid.UUID,
    user: CurrentUser,
    db: DB,
    after: int | None = Query(None, description="Resume from this sequence number"),
    last_event_id: Annotated[str | None, Header()] = None,
) -> StreamingResponse:
    """SSE stream of run events.

    Reconnect by sending the last received event id in the Last-Event-ID header
    or the ?after query param.  Each event carries a numeric `id` field.
    The stream ends with a synthetic ``{"kind": "done"}`` event when the run
    reaches a terminal status.
    """
    owned_run(db, run_id, user)     # fast auth check before opening the stream
    # The request-scoped session is only torn down after the StreamingResponse
    # finishes. Release it now so we don't sit "idle in transaction" (holding
    # row/table locks) for the whole life of the stream; generate() opens its
    # own short-lived sessions per poll.
    db.commit()
    db.close()
    # Browsers send Last-Event-ID automatically on EventSource reconnect; it wins over ?after.
    raw_cursor = last_event_id if last_event_id not in (None, "") else after
    try:
        cursor = int(raw_cursor) if raw_cursor is not None else 0
    except ValueError as exc:
        raise HTTPException(400, "bad_cursor") from exc
    if cursor < 0:
        raise HTTPException(400, "bad_cursor")

    async def generate():
        nonlocal cursor
        while True:
            if await request.is_disconnected():
                return                      # stop polling when the client goes away
            sess = SessionLocal()
            try:
                events = sess.scalars(
                    select(RunEvent)
                    .where(RunEvent.run_id == run_id, RunEvent.sequence > cursor)
                    .order_by(RunEvent.sequence)
                    .limit(50)
                ).all()
                for ev in events:
                    cursor = ev.sequence
                    # Emit with `event:` header so stream.ts parseBlock can read the type.
                    # Data is wrapped as {"data": {...}} to match the old wire format.
                    payload = json.dumps({"data": ev.data or {}})
                    yield f"id: {ev.sequence}\nevent: {ev.kind}\ndata: {payload}\n\n"

                if not events:
                    r = sess.get(Run, run_id)
                    if r and r.status in TERMINAL:
                        yield 'event: done\ndata: {"data":{}}\n\n'
                        return
            finally:
                sess.close()
            await asyncio.sleep(0.5)

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@router.get("/runs/{run_id}/trace")
def get_trace(
    run_id: uuid.UUID, user: CurrentUser, db: DB,
    raw: int = Query(0, description="Return raw event log when non-zero"),
) -> dict:
    """Step-by-step trace of searches, page opens, and the final answer."""
    run = owned_run(db, run_id, user)
    if raw:
        return trace_svc.raw_trace(db, run) or {"run_id": str(run_id), "events": []}
    return trace_svc.trace_view(db, run)


@router.get("/runs/{run_id}/evidence")
def get_evidence(run_id: uuid.UUID, user: CurrentUser, db: DB) -> dict:
    """URLs the model encountered — searched, opened, and/or cited."""
    return trace_svc.evidence_view(db, owned_run(db, run_id, user))


@router.get("/runs/{run_id}/takeaways")
def get_takeaways(run_id: uuid.UUID, user: CurrentUser, db: DB) -> dict:
    """Deterministic facts: opened N URLs, cited M, objective passed/failed."""
    return checks.takeaways(db, owned_run(db, run_id, user))


@router.get("/runs/{run_id}/review")
def get_review(run_id: uuid.UUID, user: CurrentUser, db: DB) -> RunReviewOut:
    """Deterministic objective check — computed on first GET, cached as RunReview row."""
    run = owned_run(db, run_id, user)
    if run.status not in TERMINAL:
        raise HTTPException(404, "run_not_terminal")
    review = checks.get_or_create_review(db, run)
    return RunReviewOut(
        id=review.id, run_id=review.run_id, version=review.version,
        status=review.status, checks=review.checks, created_at=review.created_at,
    )


@router.post("/runs/{run_id}/cancel", status_code=202)
def cancel_run(run_id: uuid.UUID, user: AuthedUser, db: DB) -> dict:
    """Signal the runner to stop. Sets status to 'cancelled'."""
    experiment_id = owned_run(db, run_id, user).experiment_id
    result = svc.cancel_run(db, user, run_id)
    if experiment_id is not None:
        # A queued run has no worker to report it, so tell the Experiment here.
        db.commit()
        experiments.on_run_settled(experiment_id)
    return result


# ── WorldEffects (read-only) ──────────────────────────────────────────────────

@router.get("/runs/{run_id}/effects")
def list_effects(run_id: uuid.UUID, user: CurrentUser, db: DB) -> dict:
    """World rules that fired during this run, with similarity scores."""
    return {"effects": [_effect(e) for e in svc.list_effects(db, user, run_id)]}
