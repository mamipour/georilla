"""Build trace and evidence views from RunEvent and SourceObservation rows."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models import Run, RunEvent, SourceObservation


def trace_view(db: Session, run: Run) -> dict:
    """Return events in SSE-compatible format so the frontend can call reduceRun on them."""
    events = list(db.scalars(
        select(RunEvent).where(RunEvent.run_id == run.id).order_by(RunEvent.sequence)
    ))
    # Each event mirrors the SseEvent type on the frontend:
    #   { id: number; type: string; data: { data?: Record<string, unknown> } }
    sse_events = [
        {"id": e.sequence, "type": e.kind, "data": {"data": e.data or {}}}
        for e in events
    ]
    return {
        "run_id": str(run.id),
        "status": run.status,
        "mode": run.mode or "instrumented",
        "error_category": run.error_category,
        "sources": run.citation_registry or [],
        "metrics": run.metrics,
        "events": sse_events,
    }


def raw_trace(db: Session, run: Run) -> dict | None:
    """Unprocessed event log — every RunEvent as-is."""
    events = list(db.scalars(
        select(RunEvent).where(RunEvent.run_id == run.id).order_by(RunEvent.sequence)
    ))
    if not events:
        return None
    return {
        "run_id": str(run.id),
        "events": [
            {
                "sequence": e.sequence,
                "kind": e.kind,
                "data": e.data or {},
                "created_at": e.created_at.isoformat(),
            }
            for e in events
        ],
    }


def evidence_view(db: Session, run: Run) -> dict:
    """URLs the model encountered — searched, opened, and/or cited."""
    observations = list(db.scalars(
        select(SourceObservation)
        .where(SourceObservation.run_id == run.id)
        .order_by(SourceObservation.sequence)
    ))
    return {
        "run_id": str(run.id),
        "sources": [
            {
                "url": o.url,
                "title": o.title,
                "snippet": o.snippet,
                "opened": o.opened,
                "cited": o.cited,
                "turn": o.turn,
                "sequence": o.sequence,
            }
            for o in observations
        ],
    }
