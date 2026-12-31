"""Observation batches, competitors, and what the observations add up to."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.app.db import session_scope
from backend.app.measure.identity import host_of
from backend.app.models import (
    Competitor,
    Conversation,
    Message,
    Project,
    Question,
    Run,
    RunMention,
    RunQuery,
    SourceObservation,
    World,
)
from backend.app.observe import targets as registry
from backend.app.observe.runner import remeasure_project
from backend.app.services.ownership import owned_project, owned_question

MAX_K = 20
SCHEDULE_EVERY = timedelta(hours=24)


# ── Engine targets ────────────────────────────────────────────────────────────

def list_targets() -> list[dict]:
    return [target.describe() for target in registry.TARGETS.values()]


def project_targets(project: Project) -> list[str]:
    """The targets a project observes on: its own choice, or every configured one."""
    available = registry.configured_keys()
    chosen = [key for key in (project.engine_targets or []) if key in available]
    return chosen or available


def check_targets(keys: list[str]) -> list[str]:
    keys = list(dict.fromkeys(keys))
    for key in keys:
        target = registry.get(key)
        if target is None:
            raise HTTPException(422, "engine_target_unknown")
        if not registry.configured(target):
            raise HTTPException(422, "engine_target_not_configured")
    return keys


# ── Competitors ───────────────────────────────────────────────────────────────

def _clean(values: list[str]) -> list[str]:
    return list(dict.fromkeys(v.strip() for v in values if v.strip()))


def list_competitors(db: Session, user, project_id: uuid.UUID) -> list[Competitor]:
    owned_project(db, project_id, user)
    return list(db.scalars(
        select(Competitor).where(Competitor.project_id == project_id, Competitor.archived_at.is_(None))
        .order_by(Competitor.created_at, Competitor.id)
    ))


def create_competitor(db: Session, user, project_id: uuid.UUID, name: str, aliases: list[str], domains: list[str]) -> Competitor:
    owned_project(db, project_id, user)
    name = " ".join(name.split())
    if not name:
        raise HTTPException(422, "competitor_name_required")
    row = Competitor(project_id=project_id, name=name[:200], aliases=_clean(aliases), domains=_clean(domains))
    db.add(row)
    db.flush()
    # Observations already stored are measured again against the new list.
    remeasure_project(db, project_id)
    return row


def owned_competitor(db: Session, user, competitor_id: uuid.UUID) -> Competitor:
    row = db.get(Competitor, competitor_id)
    if row is None or row.archived_at is not None:
        raise HTTPException(404, "not_found")
    owned_project(db, row.project_id, user)
    return row


def update_competitor(db: Session, user, competitor_id: uuid.UUID, patch: dict) -> Competitor:
    row = owned_competitor(db, user, competitor_id)
    if patch.get("name") is not None:
        name = " ".join(patch["name"].split())
        if not name:
            raise HTTPException(422, "competitor_name_required")
        row.name = name[:200]
    if patch.get("aliases") is not None:
        row.aliases = _clean(patch["aliases"])
    if patch.get("domains") is not None:
        row.domains = _clean(patch["domains"])
    db.flush()
    remeasure_project(db, row.project_id)
    return row


def archive_competitor(db: Session, user, competitor_id: uuid.UUID) -> uuid.UUID:
    row = owned_competitor(db, user, competitor_id)
    row.archived_at = datetime.now(UTC)
    db.flush()
    remeasure_project(db, row.project_id)
    return row.id


# ── Queueing observations ─────────────────────────────────────────────────────

def runs_queued_today(db: Session, project_id: uuid.UUID) -> int:
    midnight = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    return db.scalar(
        select(func.count(Run.id)).join(Conversation, Conversation.id == Run.conversation_id)
        .where(Conversation.project_id == project_id, Run.mode == "native", Run.created_at >= midnight)
    ) or 0


def _default_world(db: Session, project_id: uuid.UUID) -> World:
    world = db.scalar(select(World).where(World.project_id == project_id, World.is_default)) or db.scalar(
        select(World).where(World.project_id == project_id, World.archived_at.is_(None)).order_by(World.created_at)
    )
    if world is None:
        raise HTTPException(409, "project_has_no_world")
    return world


def _queue(db: Session, project: Project, world: World, question: Question, target_key: str) -> Run:
    """One observation run in its own single-turn system conversation."""
    target = registry.TARGETS[target_key]
    conversation = Conversation(
        project_id=project.id, world_id=world.id, kind="system",
        title=f"{target.engine}: {question.text}"[:200], model=target.model()[:80], effort="default",
    )
    db.add(conversation)
    db.flush()
    run = Run(
        conversation_id=conversation.id, status="queued", mode="native", engine_target=target_key,
        question_id=question.id,
        config={
            "question": question.text, "model": target.model(), "effort": "default",
            # Fixed when queued, so a later change of the setting does not alter a waiting run.
            "force_search": bool(project.observe_force_search and target.can_force_search),
        },
    )
    db.add(run)
    db.flush()
    db.add(Message(conversation_id=conversation.id, ordinal=1, role="user", content=question.text, run_id=run.id))
    db.add(Message(conversation_id=conversation.id, ordinal=2, role="assistant", content="", run_id=run.id))
    return run


def queue_batch(
    db: Session, project: Project, questions: list[Question], target_keys: list[str], k: int, *, partial: bool,
) -> int:
    """Queue k runs per question per target, within the project's daily cap.

    With `partial`, a batch that does not fit is cut at the cap (the scheduler);
    without it the whole batch is refused (a person asked for it and should
    know it did not all happen).
    """
    wanted = len(questions) * len(target_keys) * k
    room = max(0, project.daily_run_cap - runs_queued_today(db, project.id))
    if wanted > room and not partial:
        raise HTTPException(409, "daily_run_cap_reached")
    world = _default_world(db, project.id)
    queued = 0
    for question in questions:
        for target_key in target_keys:
            for _ in range(k):
                if queued >= room:
                    db.flush()
                    return queued
                _queue(db, project, world, question, target_key)
                queued += 1
    db.flush()
    return queued


def observe_question(db: Session, user, question_id: uuid.UUID, target_keys: list[str] | None, k: int | None) -> dict:
    question = owned_question(db, question_id, user)
    if question.status != "accepted":
        raise HTTPException(409, "question_not_accepted")       # a candidate is reviewed before it is observed
    project = owned_project(db, question.project_id, user)
    return _observe(db, project, [question], target_keys, k)


def observe_project(db: Session, user, project_id: uuid.UUID, target_keys: list[str] | None, k: int | None) -> dict:
    project = owned_project(db, project_id, user)
    return _observe(db, project, accepted_questions(db, project.id), target_keys, k)


def accepted_questions(db: Session, project_id: uuid.UUID) -> list[Question]:
    return list(db.scalars(
        select(Question).where(
            Question.project_id == project_id, Question.archived_at.is_(None), Question.status == "accepted",
        ).order_by(Question.created_at, Question.id)
    ))


def _observe(db: Session, project: Project, questions: list[Question], target_keys: list[str] | None, k: int | None) -> dict:
    keys = check_targets(target_keys) if target_keys else project_targets(project)
    if not keys:
        raise HTTPException(409, "no_engine_target_configured")
    if not questions:
        raise HTTPException(422, "questions_required")
    runs = k if k is not None else project.observe_k
    if not 1 <= runs <= MAX_K:
        raise HTTPException(422, "k_out_of_range")
    queued = queue_batch(db, project, questions, keys, runs, partial=False)
    return {"queued": queued, "targets": keys, "k": runs, "questions": len(questions)}


def run_due_schedules() -> int:
    """Queue the daily batch of every project whose schedule is on and due. Called by the worker."""
    total = 0
    now = datetime.now(UTC)
    with session_scope() as db:
        due = list(db.scalars(
            select(Project).where(
                Project.schedule_enabled, Project.archived_at.is_(None),
                (Project.next_observation_at.is_(None)) | (Project.next_observation_at <= now),
            ).with_for_update(skip_locked=True)
        ))
        for project in due:
            keys = project_targets(project)
            questions = accepted_questions(db, project.id)
            # Questions of an Experiment being validated go first: when the daily limit cuts the
            # batch, it cuts the others before it cuts a before-and-after comparison in progress.
            from backend.app.services import validate

            first = validate.tracked_question_ids(db, project.id, now)
            questions.sort(key=lambda question: str(question.id) not in first)
            if keys and questions:
                total += queue_batch(db, project, questions, keys, project.observe_k, partial=True)
            project.next_observation_at = now + SCHEDULE_EVERY
    return total


# ── What the observations say ─────────────────────────────────────────────────

# How many answers a Question's page lists per engine. An answer's number is its place in that list.
LISTED_RUNS = 40

def _forced(run: Run) -> bool:
    """Whether this run was (or will be) made to search, rather than left to choose."""
    if run.metrics and "forced_search" in run.metrics:
        return bool(run.metrics["forced_search"])
    return bool((run.config or {}).get("force_search"))


def in_mode(runs: list[Run], project: Project) -> tuple[list[Run], int]:
    """The runs made under the project's current search setting, and how many were not.

    A forced search and a free one answer different questions, so their rates
    are never pooled.
    """
    kept = []
    for run in runs:
        target = registry.get(run.engine_target or "")
        mode = bool(project.observe_force_search and target and target.can_force_search)
        if _forced(run) == mode:
            kept.append(run)
    return kept, len(runs) - len(kept)


def has_competitors(db: Session, project_id: uuid.UUID) -> bool:
    return bool(db.scalar(select(func.count(Competitor.id)).where(
        Competitor.project_id == project_id, Competitor.archived_at.is_(None),
    )))


def rates(runs: list[Run], *, rivals: bool = True) -> dict:
    """Rates over completed runs. Without competitors on record (`rivals` false) openness
    has no meaning, so it is left empty instead of reading as 100% open."""
    done = [r for r in runs if r.status == "completed" and r.metrics]
    count = len(done)

    def share(key: str) -> float | None:
        return sum(1 for r in done if r.metrics.get(key)) / count if count else None

    rival = sum(1 for r in done if r.metrics.get("competitor_mentioned") or r.metrics.get("competitor_cited"))
    return {
        "runs": count,
        "active": sum(1 for r in runs if r.status in ("queued", "running")),
        # Runs where a name matched but no model could confirm it meant the brand.
        "unconfirmed_mentions": sum(
            1 for r in done if any(c.get("confirmed") is None for c in r.metrics.get("mention_checks") or [])
        ),
        # Runs that name the brand only to say the engine could not find it.
        "not_found_mentions": sum(1 for r in done if r.metrics.get("mentioned") and r.metrics.get("not_found")),
        "not_completed": sum(1 for r in runs if r.status not in ("queued", "running", "completed")),
        "mention_rate": share("mentioned"),
        "citation_rate": share("cited"),
        "searched_rate": share("searched"),
        "visibility_share": sum(float(r.metrics.get("visibility_share") or 0) for r in done) / count if count else None,
        "openness": 1 - rival / count if count and rivals else None,
    }


def _trend(runs: list[Run], rivals: bool) -> list[dict]:
    """Rates per day (UTC) the runs were made, oldest first."""
    by_day: dict[str, list[Run]] = {}
    for run in runs:
        if run.status == "completed":
            by_day.setdefault(run.created_at.astimezone(UTC).date().isoformat(), []).append(run)
    out = []
    for day in sorted(by_day):
        row = rates(by_day[day], rivals=rivals)
        out.append({"date": day, **{k: row[k] for k in (
            "runs", "searched_rate", "mention_rate", "citation_rate", "visibility_share", "openness",
        )}})
    return out


def native_runs(db: Session, *, project_id: uuid.UUID | None = None, question_id: uuid.UUID | None = None) -> list[Run]:
    statement = select(Run).where(Run.mode == "native", Run.question_id.is_not(None))
    if question_id is not None:
        statement = statement.where(Run.question_id == question_id)
    if project_id is not None:
        statement = statement.join(Conversation, Conversation.id == Run.conversation_id).where(
            Conversation.project_id == project_id
        )
    return list(db.scalars(statement.order_by(Run.created_at.desc(), Run.id)))


def question_stats(db: Session, user, project_id: uuid.UUID) -> dict:
    """Per question: rates over all its completed observations, and per engine target."""
    project = owned_project(db, project_id, user)
    rivals = has_competitors(db, project.id)
    grouped: dict[str, list[Run]] = {}
    for run in native_runs(db, project_id=project_id):
        grouped.setdefault(str(run.question_id), []).append(run)
    out = {}
    for question_id, every in grouped.items():
        # A Question asked only under the other search setting still gets a row, with no rates.
        runs, other_mode = in_mode(every, project)
        by_target: dict[str, list[Run]] = {}
        for run in runs:
            by_target.setdefault(run.engine_target or "", []).append(run)
        out[question_id] = {
            **rates(runs, rivals=rivals),
            "other_mode_runs": other_mode,
            "targets": {key: rates(rows, rivals=rivals) for key, rows in by_target.items()},
        }
    return out


def cited_hosts(db: Session, run_ids: list[uuid.UUID]) -> set[str]:
    if not run_ids:
        return set()
    urls = db.scalars(select(SourceObservation.url).where(
        SourceObservation.run_id.in_(run_ids), SourceObservation.cited,
    ))
    return {host_of(url) for url in urls} - {""}


def question_observations(db: Session, user, question_id: uuid.UUID) -> dict:
    """Everything observed for one Question, per engine target."""
    # `sites` reads observations through this module, so it is loaded here.
    from backend.app.services import sites

    question = owned_question(db, question_id, user)
    project = db.get(Project, question.project_id)
    rivals = has_competitors(db, project.id)
    runs = native_runs(db, question_id=question.id)
    reach = sites.reader(db, project.id)
    by_target: dict[str, list[Run]] = {}
    for run in runs:
        by_target.setdefault(run.engine_target or "", []).append(run)

    out = []
    for key, every in by_target.items():
        rows, other_mode = in_mode(every, project)
        done = [r for r in rows if r.status == "completed"]
        ids = [r.id for r in done]
        queries: dict[str, int] = {}
        if ids:
            for query, count in db.execute(
                select(RunQuery.query, func.count(func.distinct(RunQuery.run_id)))
                .where(RunQuery.run_id.in_(ids)).group_by(RunQuery.query)
            ):
                queries[query] = count
        # What each answer did by itself, for the list of answers.
        searches: dict[uuid.UUID, int] = {}
        named: dict[uuid.UUID, list[str]] = {}
        cited: dict[uuid.UUID, set[str]] = {}
        if ids:
            searches = dict(db.execute(
                select(RunQuery.run_id, func.count(func.distinct(RunQuery.query)))
                .where(RunQuery.run_id.in_(ids)).group_by(RunQuery.run_id)
            ).all())
            for run_id, name in db.execute(
                select(RunMention.run_id, RunMention.name)
                .where(RunMention.run_id.in_(ids), RunMention.kind == "competitor").order_by(RunMention.position)
            ):
                named.setdefault(run_id, []).append(name)
        sources: dict[str, dict] = {}
        if ids:
            for observation in db.scalars(select(SourceObservation).where(SourceObservation.run_id.in_(ids))):
                entry = sources.get(observation.url)
                if entry is None:
                    # Whether a mention could be had on the site, for a third party's.
                    label = reach(host_of(observation.url), observation.domain_class)
                    entry = sources[observation.url] = {
                        "url": observation.url, "title": observation.title, "domain_class": observation.domain_class,
                        "reach": label["reach"] if label else None, "retrieved_runs": 0, "cited_runs": 0,
                    }
                entry["retrieved_runs"] += 1
                entry["cited_runs"] += 1 if observation.cited else 0
                if observation.cited:
                    cited.setdefault(observation.run_id, set()).add(host_of(observation.url))
        target = registry.get(key)
        out.append({
            "target": key,
            "label": target.label if target else key,
            "exposes": target.describe()["exposes"] if target else None,
            "verified_live": target.verified_live if target else False,
            "can_force_search": target.can_force_search if target else False,
            "search_forced": bool(project.observe_force_search and target and target.can_force_search),
            # Runs made under the other search setting: kept, but left out of every figure here.
            "other_mode_runs": other_mode,
            **rates(rows, rivals=rivals),
            "trend": _trend(rows, rivals),
            "queries": sorted(({"query": q, "runs": n} for q, n in queries.items()), key=lambda r: (-r["runs"], r["query"])),
            "sources": sorted(sources.values(), key=lambda s: (-s["cited_runs"], -s["retrieved_runs"], s["url"]))[:50],
            "run_list": [
                {
                    "id": str(r.id), "conversation_id": str(r.conversation_id), "status": r.status,
                    "created_at": r.created_at, "error_category": r.error_category,
                    "mentioned": (r.metrics or {}).get("mentioned"), "cited": (r.metrics or {}).get("cited"),
                    "not_found": bool((r.metrics or {}).get("not_found")),
                    "searched": (r.metrics or {}).get("searched"),
                    "visibility_share": (r.metrics or {}).get("visibility_share"),
                    # None for a run that did not complete: it has no answer to count in.
                    "searches": searches.get(r.id, 0) if r.status == "completed" else None,
                    "cited_sites": len(cited.get(r.id, set()) - {""}) if r.status == "completed" else None,
                    "competitors": named.get(r.id, []) if r.status == "completed" else None,
                }
                for r in rows[:LISTED_RUNS]
            ],
        })
    out.sort(key=lambda row: row["target"])
    return {
        "question_id": str(question.id), "text": question.text,
        "targets": out, "has_competitors": rivals,
        "queued_today": runs_queued_today(db, question.project_id),
    }


def default_target_for_run(engine_target: str | None) -> str:
    """The target a single native run uses: the one named, or the first configured."""
    if engine_target:
        return check_targets([engine_target])[0]
    keys = registry.configured_keys()
    if not keys:
        raise HTTPException(409, "no_engine_target_configured")
    return keys[0]


def settings_view(project: Project) -> dict:
    return {
        "engine_targets": list(project.engine_targets or []), "observe_k": project.observe_k,
        "schedule_enabled": project.schedule_enabled, "daily_run_cap": project.daily_run_cap,
        "next_observation_at": project.next_observation_at,
        "defaults": {"k": settings.observe_default_k, "daily_run_cap": settings.observe_daily_run_cap},
    }
