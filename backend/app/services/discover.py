"""Discover for the API: Offerings, the candidate review queue, and starting generation."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.adapters import engine as engines
from backend.app.discover import directness as rule
from backend.app.discover import generate, jobs, mining
from backend.app.models import Job, Need, Offering, Project, Question, Run, RunQuery
from backend.app.services.ownership import owned_project

DECISIONS = {"accept": "accepted", "reject": "rejected", "reopen": "candidate"}
MAX_TERMS = 8


# ── Offerings ─────────────────────────────────────────────────────────────────

def _clean_list(values: list[str], limit: int, most: int) -> list[str]:
    out: list[str] = []
    for value in values:
        text = " ".join(str(value).split())[:limit]
        if text and text.casefold() not in {seen.casefold() for seen in out}:
            out.append(text)
    return out[:most]


def _offering_fields(fields: dict) -> dict:
    out: dict = {}
    if fields.get("name") is not None:
        name = " ".join(str(fields["name"]).split())[:200]
        if not name:
            raise HTTPException(422, "offering_name_required")
        out["name"] = name
    if fields.get("summary") is not None:
        out["summary"] = str(fields["summary"]).strip()[:2000]
    if fields.get("terms") is not None:
        out["terms"] = [term.lower() for term in _clean_list(fields["terms"], 60, MAX_TERMS)]
    if fields.get("page_urls") is not None:
        out["page_urls"] = _clean_list(fields["page_urls"], 500, 20)
    return out


def list_offerings(db: Session, user, project_id: uuid.UUID) -> list[Offering]:
    owned_project(db, project_id, user)
    return list(db.scalars(
        select(Offering).where(Offering.project_id == project_id, Offering.archived_at.is_(None))
        .order_by(Offering.created_at, Offering.id)
    ))


def owned_offering(db: Session, user, offering_id: uuid.UUID) -> Offering:
    row = db.get(Offering, offering_id)
    if row is None or row.archived_at is not None:
        raise HTTPException(404, "not_found")
    owned_project(db, row.project_id, user)
    return row


def create_offering(db: Session, user, project_id: uuid.UUID, fields: dict) -> Offering:
    project = owned_project(db, project_id, user)
    cleaned = _offering_fields({"summary": "", "terms": [], "page_urls": [], **fields})
    if "name" not in cleaned:
        raise HTTPException(422, "offering_name_required")
    row = Offering(project_id=project_id, origin="manual", **cleaned)
    db.add(row)
    db.flush()
    rule.recompute(db, project)
    return row


def update_offering(db: Session, user, offering_id: uuid.UUID, patch: dict) -> Offering:
    row = owned_offering(db, user, offering_id)
    for key, value in _offering_fields(patch).items():
        setattr(row, key, value)
    db.flush()
    rule.recompute(db, db.get(Project, row.project_id))
    return row


def archive_offering(db: Session, user, offering_id: uuid.UUID) -> uuid.UUID:
    row = owned_offering(db, user, offering_id)
    row.archived_at = datetime.now(UTC)
    db.flush()
    rule.recompute(db, db.get(Project, row.project_id))
    return row.id


# ── Questions as Discover shows them ──────────────────────────────────────────

def describe(db: Session, questions: list[Question]) -> list[dict]:
    """Each Question with the Need it expresses, the Question it was mined from, and how
    often real engines issued it as a search."""
    if not questions:
        return []
    ids = [q.id for q in questions]
    needs = {n.id: n for n in db.scalars(select(Need).where(Need.id.in_({q.need_id for q in questions if q.need_id})))}
    parents = {p.id: p for p in db.scalars(
        select(Question).where(Question.id.in_({q.parent_question_id for q in questions if q.parent_question_id}))
    )}
    seen: dict[uuid.UUID, dict] = {}
    for question_id, run_id, target in db.execute(
        select(RunQuery.question_id, RunQuery.run_id, Run.engine_target)
        .join(Run, Run.id == RunQuery.run_id).where(RunQuery.question_id.in_(ids))
    ):
        entry = seen.setdefault(question_id, {"runs": set(), "engines": set()})
        entry["runs"].add(run_id)
        if target:
            entry["engines"].add(target)
    out = []
    for q in questions:
        need, parent, found = needs.get(q.need_id), parents.get(q.parent_question_id), seen.get(q.id)
        out.append({
            "id": q.id, "project_id": q.project_id, "text": q.text, "origin": q.origin, "status": q.status,
            "tags": list(q.tags or []), "directness": q.directness, "created_at": q.created_at,
            "reviewed_at": q.reviewed_at,
            "need": {"id": need.id, "text": need.text, "offering_id": need.offering_id} if need else None,
            "parent": {"id": parent.id, "text": parent.text} if parent else None,
            # Searched for by real engines: in how many runs, and by which engines.
            "searched_in_runs": len(found["runs"]) if found else 0,
            "searched_by": sorted(found["engines"]) if found else [],
        })
    return out


def list_candidates(db: Session, user, project_id: uuid.UUID, status: str = "candidate") -> list[dict]:
    owned_project(db, project_id, user)
    if status not in ("candidate", "rejected"):
        raise HTTPException(422, "status_not_allowed")
    rows = list(db.scalars(
        select(Question).where(
            Question.project_id == project_id, Question.archived_at.is_(None), Question.status == status,
        ).order_by(Question.created_at, Question.id)
    ))
    described = describe(db, rows)
    # Questions written for the project come first, in the order they were proposed. The searches
    # engines ran follow, the ones most runs issued first: they are search words, not questions.
    described.sort(key=lambda row: (row["origin"] == "mined", -row["searched_in_runs"]))
    return described


def review(db: Session, user, project_id: uuid.UUID, question_ids: list[uuid.UUID], decision: str) -> dict:
    """Accept or reject candidates, or put rejected ones back in the queue."""
    owned_project(db, project_id, user)
    if decision not in DECISIONS:
        raise HTTPException(422, "decision_not_allowed")
    rows = list(db.scalars(select(Question).where(
        Question.id.in_(question_ids), Question.project_id == project_id, Question.archived_at.is_(None),
    )))
    if len(rows) != len(set(question_ids)):
        raise HTTPException(404, "not_found")
    changed = 0
    for row in rows:
        allowed = row.status == "rejected" if decision == "reopen" else row.status in ("candidate", "rejected")
        if not allowed:
            continue        # an accepted Question leaves the list by being removed, not by review
        row.status = DECISIONS[decision]
        row.reviewed_at = None if decision == "reopen" else datetime.now(UTC)
        changed += 1
    db.flush()
    return {"changed": changed, "decision": decision}


# ── Generation ────────────────────────────────────────────────────────────────

def _job(job: Job | None) -> dict | None:
    if job is None:
        return None
    return {
        "id": job.id, "kind": job.kind, "status": job.status, "error": job.error,
        "result": job.result, "created_at": job.created_at, "updated_at": job.updated_at,
    }


def _active_job(db: Session, project_id: uuid.UUID) -> Job | None:
    return db.scalar(select(Job).where(
        Job.project_id == project_id, Job.kind.in_(jobs.KINDS), Job.status.in_(("queued", "running")),
    ).order_by(Job.created_at.desc()).limit(1))


def overview(db: Session, user, project_id: uuid.UUID) -> dict:
    """What Discover has to work with, what it would cost to run, and how the last run went."""
    project = owned_project(db, project_id, user)
    offerings = list_offerings(db, user, project_id)
    by_status = dict(db.execute(
        select(Question.status, func.count()).where(Question.project_id == project_id, Question.archived_at.is_(None))
        .group_by(Question.status)
    ).all())
    by_origin = dict(db.execute(
        select(Question.origin, func.count()).where(
            Question.project_id == project_id, Question.archived_at.is_(None), Question.status == "candidate",
        ).group_by(Question.origin)
    ).all())
    latest = db.scalar(select(Job).where(Job.project_id == project_id, Job.kind.in_(jobs.KINDS))
                       .order_by(Job.created_at.desc()).limit(1))
    needs = db.scalar(select(func.count()).where(Need.project_id == project_id, Need.archived_at.is_(None))) or 0
    return {
        "project_id": project.id,
        "offerings": len(offerings),
        "needs": needs,
        # Without Offering terms, "adjacent" and "indirect" cannot be told apart.
        "has_offering_terms": any(o.terms for o in offerings),
        "has_site_or_description": bool(project.website_url.strip() or (project.description or "").strip()),
        "candidates": by_status.get("candidate", 0), "rejected": by_status.get("rejected", 0),
        "accepted": by_status.get("accepted", 0),
        "candidates_by_origin": by_origin,
        "unmined_searches": mining.unmined_count(db, project_id),
        "model": generate.model(), "model_configured": engines.configured(),
        "model_calls": {
            jobs.OFFERINGS: jobs.model_calls(jobs.OFFERINGS, len(offerings)),
            jobs.QUESTIONS: jobs.model_calls(jobs.QUESTIONS, len(offerings)),
        },
        "job": _job(latest),
    }


def start(db: Session, user, project_id: uuid.UUID, kind: str) -> dict:
    """Queue a generation job. One at a time per project."""
    project = owned_project(db, project_id, user)
    if kind not in jobs.KINDS:
        raise HTTPException(422, "job_kind_not_allowed")
    if not engines.configured():
        raise HTTPException(409, "model_not_configured")
    if not project.website_url.strip() and not (project.description or "").strip():
        raise HTTPException(409, "nothing_to_read")
    if _active_job(db, project_id) is not None:
        raise HTTPException(409, "discover_job_running")
    job = Job(kind=kind, status="queued", owner_id=user.id, project_id=project_id, payload={})
    db.add(job)
    db.flush()
    return _job(job)


def mine(db: Session, user, project_id: uuid.UUID) -> dict:
    owned_project(db, project_id, user)
    return mining.mine_project(db, project_id)
