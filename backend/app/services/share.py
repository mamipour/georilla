"""Read-only links to one Experiment result or to the Outcomes summary.

A link carries a random token. Only its SHA-256 digest is stored, so the link
can be shown once, when it is made, and a copy of the database opens nothing.
What a link shows is built field by field from an allow-list: no ids that the
API accepts, no run or conversation, no token counts and no cost.
"""
from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.app.models import Experiment, Project, ShareLink
from backend.app.services import validate
from backend.app.services.ownership import owned_experiment, owned_project

KINDS = ("experiment", "outcomes")
_METRIC = ("baseline", "treatment", "difference", "low", "high", "verdict", "reason")
_CONDITION = ("runs", "visibility_share", "citation_rate", "mention_rate")
_CELL = (
    "days", "due_on", "state", "days_left", "grade", "reason", "direction", "metric", "predicted",
    "before_rate", "after_rate", "difference", "low", "high", "before_runs", "after_runs",
)


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _view(db: Session, row: ShareLink, now: datetime) -> dict:
    experiment = db.get(Experiment, row.experiment_id) if row.experiment_id else None
    return {
        "id": str(row.id), "kind": row.kind,
        "experiment_id": str(row.experiment_id) if row.experiment_id else None,
        "experiment_name": experiment.name if experiment else None,
        "created_at": row.created_at, "expires_at": row.expires_at, "revoked_at": row.revoked_at,
        "opened_count": row.opened_count, "last_opened_at": row.last_opened_at,
        "state": "revoked" if row.revoked_at else "expired" if row.expires_at <= now else "active",
    }


def create(db: Session, user, project_id: uuid.UUID, kind: str, experiment_id: uuid.UUID | None, days: int | None) -> dict:
    project = owned_project(db, project_id, user)
    if kind not in KINDS:
        raise HTTPException(422, "share_kind_unknown")
    lifetime = days if days is not None else settings.share_link_default_days
    if not 1 <= lifetime <= settings.share_link_max_days:
        raise HTTPException(422, "share_days_out_of_range")
    experiment = None
    if kind == "experiment":
        if experiment_id is None:
            raise HTTPException(422, "experiment_required")
        experiment = owned_experiment(db, experiment_id, user)
        if experiment.project_id != project.id:
            raise HTTPException(422, "experiment_not_in_project")
        if experiment.status not in ("finished", "stopped"):
            raise HTTPException(409, "experiment_not_finished")
    token = secrets.token_urlsafe(32)
    now = datetime.now(UTC)
    row = ShareLink(
        project_id=project.id, kind=kind, experiment_id=experiment.id if experiment else None,
        token_hash=digest(token), created_by=user.id, created_at=now, expires_at=now + timedelta(days=lifetime),
    )
    db.add(row)
    db.flush()
    # The only time the token leaves the server. It is not stored and cannot be shown again.
    return {**_view(db, row, now), "token": token}


def list_links(db: Session, user, project_id: uuid.UUID) -> list[dict]:
    owned_project(db, project_id, user)
    now = datetime.now(UTC)
    rows = db.scalars(
        select(ShareLink).where(ShareLink.project_id == project_id).order_by(ShareLink.created_at.desc(), ShareLink.id)
    )
    return [_view(db, row, now) for row in rows]


def revoke(db: Session, user, link_id: uuid.UUID) -> dict:
    row = db.get(ShareLink, link_id)
    if row is None:
        raise HTTPException(404, "not_found")
    owned_project(db, row.project_id, user)
    now = datetime.now(UTC)
    if row.revoked_at is None:
        row.revoked_at = now
        db.flush()
    return _view(db, row, now)


# ── What a link shows ─────────────────────────────────────────────────────────

def _pick(source: dict | None, keys: tuple[str, ...]) -> dict:
    return {key: (source or {}).get(key) for key in keys}


def experiment_view(experiment: Experiment) -> dict:
    result = experiment.result or {}
    runs = result.get("runs") or {}
    return {
        "name": experiment.name, "hypothesis": experiment.hypothesis, "status": experiment.status,
        "verdict": experiment.verdict, "stop_reason": experiment.stop_reason, "n": experiment.n,
        "finished_at": experiment.finished_at,
        "metrics": {metric: _pick(found, _METRIC) for metric, found in (result.get("metrics") or {}).items()},
        "questions": [
            {
                "text": row.get("text", ""), "difference": row.get("difference"),
                "baseline": _pick(row.get("baseline"), _CONDITION), "treatment": _pick(row.get("treatment"), _CONDITION),
            }
            for row in result.get("questions") or []
        ],
        "runs": {"expected": runs.get("expected"), "completed": runs.get("completed")},
    }


def outcomes_view(overview: dict) -> dict:
    return {
        "targets": overview["targets"],
        "hit_rate": overview["hit_rate"],
        "checkpoints": overview["checkpoints"], "before_days": overview["before_days"], "after_days": overview["after_days"],
        "experiments": [
            {
                "name": row["name"], "finished_at": row["finished_at"], "questions": row["questions"],
                "prediction": row["prediction"], "supported_metrics": row["supported_metrics"],
                "shipped_change": _pick(row["shipped_change"], ("url", "applied_on")) if row["shipped_change"] else None,
                "reference_date": row["reference_date"],
                "trend_start": row["trend_start"], "trend_end": row["trend_end"], "trend": row["trend"],
                "cells": {key: [{k: cell.get(k) for k in _CELL if k in cell} for cell in cells] for key, cells in row["cells"].items()},
            }
            for row in overview["experiments"]
        ],
    }


def open_link(db: Session, token: str) -> dict:
    """What the holder of a token may read. No account is involved."""
    row = db.scalar(select(ShareLink).where(ShareLink.token_hash == digest(token))) if token else None
    if row is None or row.revoked_at is not None:
        raise HTTPException(404, "link_not_found")
    now = datetime.now(UTC)
    if row.expires_at <= now:
        raise HTTPException(410, "link_expired")
    project = db.get(Project, row.project_id)
    if project is None or project.archived_at is not None:
        raise HTTPException(404, "link_not_found")
    out: dict = {
        "kind": row.kind, "project": project.name, "as_of": now, "expires_at": row.expires_at,
        # A reader with no account must also be told when the answers behind a page are scripted.
        "fixture": settings.fixture_mode,
    }
    if row.kind == "experiment":
        experiment = db.get(Experiment, row.experiment_id)
        if experiment is None:
            raise HTTPException(404, "link_not_found")
        from backend.app.services import experiments

        # The figure the verdict rests on, so the page names the right one.
        out["experiment"] = {**experiment_view(experiment), "judged_on": experiments.judged_on(db, experiment)}
    else:
        out["outcomes"] = outcomes_view(validate._overview(db, project, now))
    row.opened_count += 1
    row.last_opened_at = now
    db.flush()
    return out
