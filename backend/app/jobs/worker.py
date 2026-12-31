"""Background worker — claims queued Runs one at a time and executes them.

Run this as a separate process alongside the web server::

    uv run python -m backend.app.jobs.worker

The worker uses ``SELECT ... FOR UPDATE SKIP LOCKED``, so several worker
processes can run against the same database without double-processing a run.
An Experiment queues many runs; start more workers to run them side by side.

A worker beats on a timer for as long as it holds a run, including while the
model is silent. If a worker dies, its run stops beating and any worker marks
it interrupted after ``RUN_STALE_SECONDS``, so the conversation is not blocked
for ever.
"""

from __future__ import annotations

import logging
import signal
import threading
import time
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, update

from backend.app import logs
from backend.app.adapters.runner import execute
from backend.app.config import settings
from backend.app.db import session_scope
from backend.app.models import Run, RunEvent

logger = logging.getLogger(__name__)

RECLAIM_EVERY_SECONDS = 30.0
SCHEDULE_EVERY_SECONDS = 60.0
BRIDGE_EVERY_SECONDS = 60.0     # how often an idle worker looks for a graph to rebuild
GRADE_EVERY_SECONDS = 300.0     # how often due Validate checkpoints are graded
COUNT_EVERY_SECONDS = 300.0      # how often run counts are written to the log
HEARTBEAT_SECONDS = 15.0


class Heartbeat:
    """Keeps a run's heartbeat fresh from a background thread while it executes.

    The runner also beats when it writes events, but a model can stay silent for
    longer than the stale limit (a slow first token, a retry after a timeout),
    and another worker must not take that silence for a dead worker.
    """

    def __init__(self, run_id: uuid.UUID) -> None:
        self.run_id = run_id
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._beat, name=f"heartbeat-{run_id}", daemon=True)

    def __enter__(self) -> Heartbeat:
        self._thread.start()
        return self

    def __exit__(self, *_exc) -> None:
        self._stop.set()
        self._thread.join(timeout=5)

    def _beat(self) -> None:
        while not self._stop.wait(HEARTBEAT_SECONDS):
            try:
                with session_scope() as db:
                    db.execute(
                        update(Run)
                        .where(Run.id == self.run_id, Run.status == "running")
                        .values(heartbeat_at=datetime.now(UTC))
                    )
            except Exception:  # a failed beat must never take the run down
                logger.warning("heartbeat failed for run %s", self.run_id, exc_info=True)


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
    logger.info("processing run %s", run_id, extra={"run_id": str(run_id)})
    with Heartbeat(run_id):
        status = execute(run_id, should_cancel=lambda: _should_cancel(run_id))
    logger.info("run %s → %s", run_id, status, extra={"run_id": str(run_id), "status": status})
    return status


def serve() -> None:
    """Poll for queued runs for ever. Handles SIGTERM/SIGINT by finishing the current run."""
    logs.configure("worker")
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
    scheduled_at = 0.0
    bridged_at = 0.0
    graded_at = 0.0
    counted_at = time.monotonic()
    while not stop:
        try:
            if time.monotonic() - scheduled_at >= SCHEDULE_EVERY_SECONDS:
                scheduled_at = time.monotonic()
                from backend.app.services import observe

                queued = observe.run_due_schedules()
                if queued:
                    logger.info("queued %d scheduled observation run(s)", queued)
            if time.monotonic() - graded_at >= GRADE_EVERY_SECONDS:
                graded_at = time.monotonic()
                from backend.app.services import validate

                graded = validate.grade_due()
                if graded:
                    logger.info("graded %d checkpoint(s)", graded, extra={"event": "checkpoints_graded", "count": graded})
            if time.monotonic() - counted_at >= COUNT_EVERY_SECONDS:
                counted_at = time.monotonic()
                from backend.app.services.overview import run_counts

                with session_scope() as db:
                    counts = run_counts(db, hours=1)
                if counts["total"]:
                    logger.info(
                        "runs in the last hour: %s", counts["by_status"],
                        extra={"event": "run_counts", **counts},
                    )
            if time.monotonic() - reclaimed_at >= RECLAIM_EVERY_SECONDS:
                reclaimed_at = time.monotonic()
                lost = reclaim_stale()
                if lost:
                    logger.warning("marked %d stale run(s) interrupted", lost)
                from backend.app.bridge import rewrite
                from backend.app.discover import jobs as discover_jobs
                from backend.app.services import needs, sites

                if discover_jobs.reclaim_stale((*discover_jobs.KINDS, rewrite.KIND, sites.KIND, needs.KIND)):
                    logger.warning("marked a stale job failed")
            result = process_one()
            if result is None:
                # No run is waiting: generation jobs a person queued in Discover go next.
                from backend.app.discover import jobs as discover_jobs

                result = discover_jobs.process_one()
                if result is None:
                    from backend.app.bridge import rewrite

                    result = rewrite.process_one()
                if result is None:
                    from backend.app.services import sites

                    result = sites.process_one()
                if result is None:
                    from backend.app.services import needs

                    result = needs.process_one()
                if result is None and time.monotonic() - bridged_at >= BRIDGE_EVERY_SECONDS:
                    # Nothing at all is waiting: bring one project's Pathways up to date.
                    bridged_at = time.monotonic()
                    from backend.app.bridge import graph

                    graph.rebuild_stale(limit=1)
        except Exception:
            logger.exception("unexpected worker error")
            result = "error"
            time.sleep(1.0)

        if result is None:
            time.sleep(0.25)    # queue empty

    logger.info("worker exited cleanly")


if __name__ == "__main__":
    serve()
