"""Background worker — claims queued Runs one at a time and executes them.

Run this as a separate process alongside the web server::

    uv run python -m backend.app.jobs.worker

The worker uses ``SELECT ... FOR UPDATE SKIP LOCKED`` so multiple worker
processes (or threads) can run safely against the same database without
double-processing a run.
"""

from __future__ import annotations

import logging
import signal
import sys
import time
import uuid

from sqlalchemy import select

from backend.app.adapters.runner import execute
from backend.app.db import session_scope
from backend.app.models import Run

logger = logging.getLogger(__name__)

TERMINAL = frozenset({
    "completed", "failed", "cancelled", "incomplete",
    "interrupted", "refused", "round_budget_exhausted", "tool_budget_exhausted",
})


# ─── Claim ────────────────────────────────────────────────────────────────────

def _claim_one() -> uuid.UUID | None:
    """Atomically claim one queued Run, setting its status to 'running'.

    Returns the run_id, or None if the queue is empty.
    """
    with session_scope() as db:
        run = db.scalar(
            select(Run)
            .where(Run.status == "queued")
            .order_by(Run.created_at)
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        if run is None:
            return None
        run.status = "running"
        return run.id


def _should_cancel(run_id: uuid.UUID) -> bool:
    """Return True if the run has been cancelled externally."""
    with session_scope() as db:
        run = db.get(Run, run_id)
        return run is None or run.status == "cancelled"


# ─── Main loop ────────────────────────────────────────────────────────────────

def process_one() -> str | None:
    """Claim and process one run. Returns the terminal status, or None if queue was empty."""
    run_id = _claim_one()
    if run_id is None:
        return None
    logger.info("processing run %s", run_id)
    status = execute(run_id, should_cancel=lambda: _should_cancel(run_id))
    logger.info("run %s → %s", run_id, status)
    return status


def serve() -> None:
    """Poll for queued runs forever. Handles SIGTERM/SIGINT gracefully."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s  %(levelname)-7s  %(name)s  %(message)s",
        datefmt="%H:%M:%S",
    )
    logger.info("worker started — polling for runs")

    stop = False

    def _on_signal(_sig, _frame):
        nonlocal stop
        logger.info("shutdown signal received — finishing current run then exiting")
        stop = True

    signal.signal(signal.SIGTERM, _on_signal)
    signal.signal(signal.SIGINT, _on_signal)

    while not stop:
        try:
            result = process_one()
        except Exception:
            logger.exception("unexpected worker error")
            result = "error"

        if result is None:
            # Queue empty — short sleep before next poll
            time.sleep(0.25)

    logger.info("worker exited cleanly")


if __name__ == "__main__":
    serve()
