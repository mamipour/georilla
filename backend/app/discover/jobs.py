"""Discover's background jobs: reading the site for Offerings, and generating Questions.

A job is queued by a person and claimed by the worker. It spends model calls, so
it never starts by itself. Its result records what was created, what was skipped
as a duplicate, and the tokens and cost of the calls.
"""
from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from backend.app.adapters import engine as engines
from backend.app.adapters.engine import EngineError, cost_of
from backend.app.config import settings
from backend.app.db import session_scope
from backend.app.discover import directness as rule
from backend.app.discover import generate
from backend.app.discover.generate import Business, GenerationError
from backend.app.discover.similar import (
    QuestionIndex,
    TextIndex,
    lock_project,
    normalise,
    ordered_times,
)
from backend.app.models import Job, Need, NeedOffering, Offering, Project, Question

logger = logging.getLogger(__name__)

OFFERINGS, QUESTIONS = "discover_offerings", "discover_questions"
KINDS = (OFFERINGS, QUESTIONS)
STALE_AFTER = timedelta(minutes=15)


def model_calls(kind: str, offerings: int, needs: int = 0) -> int:
    """How many model calls a job of this kind makes, shown before it starts."""
    if kind == OFFERINGS:
        return 1
    # One for the Questions read off the site, one for the Needs behind each Offering, and,
    # once there are Needs, one to say which Need each Question read off the site expresses.
    return 1 + min(offerings, settings.discover_max_offerings) + (1 if offerings or needs else 0)


def claim() -> uuid.UUID | None:
    with session_scope() as db:
        job = db.scalar(
            select(Job).where(Job.status == "queued", Job.kind.in_(KINDS))
            .order_by(Job.created_at, Job.id).with_for_update(skip_locked=True).limit(1)
        )
        if job is None:
            return None
        job.status = "running"
        return job.id


def reclaim_stale(kinds: tuple[str, ...] = KINDS) -> int:
    """A job whose worker died is marked failed, so the person can start it again."""
    with session_scope() as db:
        stale = list(db.scalars(
            select(Job).where(Job.status == "running", Job.kind.in_(kinds), Job.updated_at < datetime.now(UTC) - STALE_AFTER)
            .with_for_update(skip_locked=True)
        ))
        for job in stale:
            job.status, job.error = "failed", "interrupted"
        return len(stale)


def process_one() -> str | None:
    """Claim and run one job. Returns its final status, or None when none was queued."""
    job_id = claim()
    if job_id is None:
        return None
    logger.info("discover job %s started", job_id, extra={"job_id": str(job_id)})
    status = run(job_id)
    logger.info("discover job %s → %s", job_id, status, extra={"job_id": str(job_id), "status": status})
    return status


def _finish(job_id: uuid.UUID, status: str, *, result: dict | None = None, error: str | None = None) -> str:
    with session_scope() as db:
        job = db.get(Job, job_id)
        if job is not None:
            job.status, job.error = status, error
            if result is not None:
                job.result = result
    return status


def _still_running(job_id: uuid.UUID) -> None:
    """Move the job's clock forward after each model call, so a long job is not taken for a dead one."""
    with session_scope() as db:
        job = db.get(Job, job_id)
        if job is not None and job.status == "running":
            job.updated_at = datetime.now(UTC)


def _offering_dict(row: Offering) -> dict:
    return {"id": row.id, "name": row.name, "summary": row.summary, "terms": list(row.terms or [])}


def run(job_id: uuid.UUID) -> str:
    with session_scope() as db:
        job = db.get(Job, job_id)
        project = db.get(Project, job.project_id) if job and job.project_id else None
        if job is None or project is None:
            return _finish(job_id, "failed", error="not_found") if job else "failed"
        kind, project_id = job.kind, project.id
        business = Business(
            name=project.name, website=project.website_url, description=project.description or "",
            names=[project.name, *(project.aliases or [])],
        )
        offerings = [_offering_dict(row) for row in db.scalars(
            select(Offering).where(Offering.project_id == project_id, Offering.archived_at.is_(None))
            .order_by(Offering.created_at, Offering.id)
        )]

    usage: dict[str, int] = {}
    result: dict = {"model": generate.model(), "model_calls": 0}
    try:
        if not engines.configured():
            raise EngineError("model_not_configured")
        business.site_text, site_error = generate.read_site(business.website)
        result["site_read"], result["site_error"] = bool(business.site_text), site_error
        if not business.site_text and not business.description.strip():
            return _finish(job_id, "failed", result=_spend(result, usage), error="nothing_to_read")
        engine = engines.get_engine()
        if kind == OFFERINGS:
            suggested = generate.suggest_offerings(engine, business, usage)
            result["model_calls"] = 1
            result.update(_save_offerings(project_id, suggested))
        else:
            seeded = generate.seed_questions(engine, business, offerings, usage)
            result["model_calls"] = 1
            _still_running(job_id)
            expanded, skipped = [], []
            for offering in offerings[:settings.discover_max_offerings]:
                result["model_calls"] += 1
                try:
                    expanded.append((offering, generate.expand_needs(engine, business, offering, usage)))
                except GenerationError as exc:
                    logger.warning("discover job %s: needs for %r unreadable: %s", job_id, offering["name"], exc)
                    skipped.append(offering["name"])
                _still_running(job_id)
            result["offerings_skipped"] = skipped
            # A Question read off the site was not written for a Need: the model says which it expresses.
            with session_scope() as db:
                known = [need.text for need in db.scalars(select(Need).where(
                    Need.project_id == project_id, Need.archived_at.is_(None)).order_by(Need.created_at, Need.id))]
            fresh = [row["need"] for _, rows in expanded for row in rows]
            needs = list(dict.fromkeys(" ".join(text.split()) for text in (*known, *fresh)))
            matched: dict[str, str | None] = {}
            if seeded and needs:
                result["model_calls"] += 1
                try:
                    found = generate.match_needs(engine, business.name, seeded, needs, usage)
                    matched = {seeded[asked]: needs[need] if need is not None else None for asked, need in found.items()}
                except (GenerationError, EngineError) as exc:
                    # The Questions are still worth keeping: they wait with no Need proposed.
                    logger.warning("discover job %s: needs of the site's questions not matched: %s", job_id, exc)
                _still_running(job_id)
            result.update(_save_questions(project_id, seeded, expanded, matched))
    except EngineError as exc:
        logger.warning("discover job %s: provider failed: %s", job_id, exc)
        return _finish(job_id, "failed", result=_spend(result, usage), error=exc.category)
    except GenerationError as exc:
        logger.warning("discover job %s: unreadable reply: %s", job_id, exc)
        return _finish(job_id, "failed", result=_spend(result, usage), error="unreadable_response")
    except Exception:
        logger.exception("discover job %s failed", job_id)
        return _finish(job_id, "failed", result=_spend(result, usage), error="job_error")
    return _finish(job_id, "done", result=_spend(result, usage))


def _spend(result: dict, usage: dict[str, int]) -> dict:
    result["usage"] = usage or None
    result["cost"] = cost_of(result["model"], usage) if usage else None
    return result


def _save_offerings(project_id: uuid.UUID, suggested: list[dict]) -> dict:
    with session_scope() as db:
        project = db.get(Project, project_id)
        known = {normalise(name) for name in db.scalars(
            select(Offering.name).where(Offering.project_id == project_id, Offering.archived_at.is_(None))
        )}
        created, times = 0, ordered_times()
        for row in suggested:
            if normalise(row["name"]) in known:
                continue
            known.add(normalise(row["name"]))
            db.add(Offering(project_id=project_id, name=row["name"], summary=row["summary"], terms=row["terms"], origin="suggested",
                            created_at=next(times)))
            created += 1
        db.flush()
        rule.recompute(db, project)
    return {"offerings_created": created, "offerings_known": len(suggested) - created}


def _save_questions(project_id: uuid.UUID, seeded: list[str], expanded: list[tuple[dict, list[dict]]],
                    matched: dict[str, str | None] | None = None) -> dict:
    """Store what one run found. `matched` says, for a Question read off the site, the text
    of the Need the model proposed for it, or None where it found none that fits."""
    with session_scope() as db:
        project = db.get(Project, project_id)
        lock_project(db, project_id)
        index = QuestionIndex(db, project_id)
        brand, terms = rule.brand_names(project), rule.offering_terms(db, project_id)
        counts = {"seeded": 0, "generated": 0, "duplicates": 0, "needs_created": 0, "needs_suggested": 0}
        times = ordered_times()

        def propose(text: str, origin: str, need_id: uuid.UUID | None = None, *,
                    suggested: uuid.UUID | None = None, basis: str | None = None) -> None:
            text = " ".join(text.split())
            match, vector = index.match(text)
            if match is not None:
                counts["duplicates"] += 1
                return
            row = Question(project_id=project_id, text=text, origin=origin, status="candidate", need_id=need_id,
                           need_basis="generated" if need_id else basis, suggested_need_id=suggested,
                           embedding=vector, directness=rule.directness(text, brand, terms), created_at=next(times))
            db.add(row)
            db.flush()
            index.add(row)
            counts[origin] += 1
            counts["needs_suggested"] += suggested is not None

        # A need already known, in the same or nearly the same words, is reused: two Offerings
        # often lead back to one need.
        needs = TextIndex()
        for need in db.scalars(select(Need).where(Need.project_id == project_id, Need.archived_at.is_(None))
                               .order_by(Need.created_at, Need.id)):
            needs.add(need.text, need)
        for offering, rows in expanded:
            for row in rows:
                need = needs.match(row["need"])
                if need is None:
                    need = Need(project_id=project_id, offering_id=offering["id"], text=row["need"], origin="generated",
                                created_at=next(times))
                    db.add(need)
                    db.flush()
                    needs.add(need.text, need)
                    counts["needs_created"] += 1
                # A need two Offerings lead to is one row, linked to both.
                if db.scalar(select(NeedOffering.id).where(NeedOffering.need_id == need.id,
                                                           NeedOffering.offering_id == offering["id"])) is None:
                    db.add(NeedOffering(need_id=need.id, offering_id=offering["id"], origin="generated"))
                    db.flush()
                for text in row["questions"]:
                    propose(text, "generated", need.id)
        # The Questions read off the site go last, so that the Needs proposed for them exist.
        # The proposal is kept apart from the Need itself until a person accepts the Question.
        for text in seeded:
            if text not in (matched or {}):
                propose(text, "seeded")
            elif matched[text] is None:
                propose(text, "seeded", basis="no_fit")
            else:
                need = needs.match(matched[text])
                propose(text, "seeded", suggested=need.id if need is not None else None)
    return {
        "candidates_seeded": counts["seeded"], "candidates_generated": counts["generated"],
        "duplicates_skipped": counts["duplicates"], "needs_created": counts["needs_created"],
        "needs_suggested": counts["needs_suggested"],
    }
