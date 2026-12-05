"""Background worker — claims queued Runs one at a time and executes them.

Run this as a separate process alongside the web server::

    uv run python -m backend.app.jobs.worker

The worker uses ``SELECT ... FOR UPDATE SKIP LOCKED``, so several worker
processes can run against the same database without double-processing a run.
An Experiment queues many runs; start more workers to run them side by side.

A worker writes a heartbeat while it runs. If a worker dies, its run stops
beating and any worker marks it interrupted after ``RUN_STALE_SECONDS``, so the
conversation is not blocked for ever.
"""

from __future__ import annotations

import logging
import signal
import time
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

from backend.app.adapters.runner import execute
from backend.app.config import settings
from backend.app.db import session_scope
from backend.app.models import Run, RunEvent

logger = logging.getLogger(__name__)

RECLAIM_EVERY_SECONDS = 30.0


def _claim_one() -> uuid.UUID | None:
    """Atomically claim one queued Run, setting its status to 'running'.

    A run started from a chat goes before Experiment runs, so a person waiting
    for an answer is not stuck behind a long Experiment.
    """
    with session_scope() as db:
        run = db.scalar(
            select(Run)
            .where(Run.status == "queued")
            .order_by(Run.experiment_id.is_not(None), Run.created_at, Run.id)
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        if run is None:
            return None
        run.status = "running"
        run.heartbeat_at = datetime.now(UTC)
        return run.id


def _should_cancel(run_id: uuid.UUID) -> bool:
    """True if the run has been cancelled or interrupted from outside."""
    with session_scope() as db:
        run = db.get(Run, run_id)
        return run is None or run.status in ("cancelled", "interrupted")


def reclaim_stale() -> int:
    """Mark running runs whose worker stopped beating as interrupted."""
    cutoff = datetime.now(UTC) - timedelta(seconds=settings.run_stale_seconds)
    experiments: set[uuid.UUID] = set()
    with session_scope() as db:
        stale = list(db.scalars(
            select(Run)
            .where(Run.status == "running", func.coalesce(Run.heartbeat_at, Run.updated_at) < cutoff)
            .with_for_update(skip_locked=True)
        ))
        for run in stale:
            run.status = "interrupted"
            run.error_category = "worker_lost"
            sequence = (db.scalar(select(func.max(RunEvent.sequence)).where(RunEvent.run_id == run.id)) or 0) + 1
            db.add(RunEvent(
                run_id=run.id, sequence=sequence, kind="run.interrupted",
                data={"status": "interrupted", "text": "", "error_type": "worker_lost"},
            ))
            if run.experiment_id is not None:
                experiments.add(run.experiment_id)
    if experiments:
        from backend.app.services import experiments as experiment_service

        for experiment_id in experiments:
            experiment_service.on_run_settled(experiment_id)
    return len(stale)


def process_one() -> str | None:
    """Claim and process one run. Returns the terminal status, or None if the queue was empty."""
    run_id = _claim_one()
    if run_id is None:
        return None
    logger.info("processing run %s", run_id)
    status = execute(run_id, should_cancel=lambda: _should_cancel(run_id))
    logger.info("run %s → %s", run_id, status)
    return status


def serve() -> None:
    """Poll for queued runs for ever. Handles SIGTERM/SIGINT by finishing the current run."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s  %(levelname)-7s  %(name)s  %(message)s",
        datefmt="%H:%M:%S",
    )
    settings.check()
    logger.info("worker started — polling for runs")

    stop = False

    def _on_signal(_sig, _frame):
        nonlocal stop
        logger.info("shutdown signal received — finishing current run then exiting")
        stop = True

    signal.signal(signal.SIGTERM, _on_signal)
    signal.signal(signal.SIGINT, _on_signal)

    reclaimed_at = 0.0
    while not stop:
        try:
            if time.monotonic() - reclaimed_at >= RECLAIM_EVERY_SECONDS:
                reclaimed_at = time.monotonic()
                lost = reclaim_stale()
                if lost:
                    logger.warning("marked %d stale run(s) interrupted", lost)
            result = process_one()
        except Exception:
            logger.exception("unexpected worker error")
            result = "error"
            time.sleep(1.0)

        if result is None:
            time.sleep(0.25)    # queue empty

    logger.info("worker exited cleanly")


if __name__ == "__main__":
    serve()
