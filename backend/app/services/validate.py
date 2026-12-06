"""Validate: what was shipped for a supported Experiment, and whether live engines moved.

A supported Experiment is tracked. Its reference date is the day a shipped change
was applied, or the day the Experiment finished while none is recorded. 7, 14 and
28 days later each engine target gets a grade: the 7 days before the checkpoint
are compared with the 14 days before the reference date.

Nothing here asks an engine anything. Grades are read from Observations the
project's schedule already made, and a window without enough of them is graded
"unobservable", not guessed.

Shipped changes and grades are append-only. Recording or correcting a change
starts a new track of checkpoints; grades of the earlier track stay on record.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from urllib.parse import urlsplit

from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, load_only

from backend.app.config import settings
from backend.app.db import session_scope
from backend.app.measure import stats
from backend.app.measure.citations import cited_numbers, visibility_share
from backend.app.measure.identity import normalize_url
from backend.app.models import (
    Conversation,
    Experiment,
    Message,
    Outcome,
    Project,
    Question,
    Run,
    ShippedChange,
)
from backend.app.observe import targets as registry
from backend.app.services import observe
from backend.app.services.ownership import owned_experiment, owned_project

CHECKPOINTS = (7, 14, 28)
BEFORE_DAYS = 14        # the window before the reference date
AFTER_DAYS = 7          # the window before each checkpoint
GRADED = ("visibility_share", "citation_rate")
SERIES = ("visibility_share", "citation_rate", "mention_rate")
MAX_AGE_DAYS = 365      # how far back a shipped change may be dated
ACTIVE = ("queued", "running")


# ── What is tracked, and from when ────────────────────────────────────────────

def graded_metric(target_key: str) -> str:
    """Visibility share where the target says which sentence each citation belongs to,
    citation rate where it only lists the URLs it cited."""
    target = registry.get(target_key)
    return "visibility_share" if target is not None and target.exposes_citation_positions is True else "citation_rate"


def prediction(experiment: Experiment) -> dict[str, dict]:
    """What the Experiment found for each metric a live engine can be graded on."""
    metrics = (experiment.result or {}).get("metrics") or {}
    return {
        metric: {key: (metrics.get(metric) or {}).get(key) for key in ("baseline", "treatment", "difference", "low", "high", "verdict")}
        for metric in GRADED
    }


def supported_metrics(experiment: Experiment) -> set[str]:
    return {metric for metric, found in prediction(experiment).items() if found["verdict"] == "supported"}


def is_tracked(experiment: Experiment) -> bool:
    return experiment.status == "finished" and experiment.finished_at is not None and bool(supported_metrics(experiment))


def tracked(db: Session, project_id: uuid.UUID) -> list[Experiment]:
    rows = db.scalars(
        select(Experiment).where(Experiment.project_id == project_id, Experiment.status == "finished")
        .order_by(Experiment.finished_at.desc(), Experiment.id)
    )
    return [row for row in rows if is_tracked(row)]


def ledger(db: Session, experiment_id: uuid.UUID) -> list[ShippedChange]:
    """Every record for an Experiment, oldest first."""
    return list(db.scalars(
        select(ShippedChange).where(ShippedChange.experiment_id == experiment_id)
        .order_by(ShippedChange.created_at, ShippedChange.id)
    ))


def in_force(rows: list[ShippedChange]) -> ShippedChange | None:
    """The newest record, unless it takes the change back."""
    return rows[-1] if rows and rows[-1].kind == "shipped" else None


@dataclass(frozen=True)
class Reference:
    day: date
    track: str
    change: ShippedChange | None


def reference(experiment: Experiment, change: ShippedChange | None) -> Reference:
    if change is not None and change.applied_on is not None:
        return Reference(change.applied_on, f"shipped:{change.id}", change)
    return Reference(experiment.finished_at.astimezone(UTC).date(), "completion", None)


def _midnight(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=UTC)


def due_at(ref: date, days: int) -> datetime:
    return _midnight(ref + timedelta(days=days))


def windows(ref: date, days: int) -> dict[str, tuple[date, date]]:
    """Both windows as [first day, day after the last]. Days are UTC days."""
    return {
        "before": (ref - timedelta(days=BEFORE_DAYS), ref),
        "after": (ref + timedelta(days=days - AFTER_DAYS), ref + timedelta(days=days)),
    }


# ── The answers a grade is read from ──────────────────────────────────────────

@dataclass
class Answers:
    """Completed live answers to an Experiment's Questions, per engine target, Question and day."""

    values: dict[str, dict[str, dict[date, list[dict]]]] = field(default_factory=dict)
    waiting: dict[str, list[datetime]] = field(default_factory=dict)    # when each unfinished run was queued
    other_setting: int = 0      # answers made under the other search setting: kept, never pooled

    def days(self, target: str, question_id: str, metric: str, start: date, end: date) -> stats.Days:
        found = self.values.get(target, {}).get(question_id, {})
        return {day.isoformat(): [row[metric] for row in rows] for day, rows in found.items() if start <= day < end}

    def count(self, target: str, start: date, end: date) -> tuple[int, int]:
        """(answers, days with at least one answer) in a window."""
        days: set[date] = set()
        answers = 0
        for by_day in self.values.get(target, {}).values():
            for day, rows in by_day.items():
                if start <= day < end:
                    days.add(day)
                    answers += len(rows)
        return answers, len(days)


def _narrowed(run: Run, answer: str, pages: set[str]) -> dict:
    """The run's figures counted over the Experiment's target pages only, as the simulated runs were."""
    numbered = {int(row["id"]): str(row["url"]) for row in run.citation_registry or [] if row.get("id") is not None}
    cited = {numbered[number] for number, _ in cited_numbers(answer, numbered)}
    return {
        "visibility_share": visibility_share(answer, numbered, lambda url: normalize_url(url) in pages),
        "citation_rate": 1.0 if any(normalize_url(url) in pages for url in cited) else 0.0,
    }


def answers(db: Session, project: Project, experiment: Experiment, start: date, end: date) -> Answers:
    question_ids = [uuid.UUID(q) for q in experiment.question_ids]
    runs = list(db.scalars(
        select(Run).join(Conversation, Conversation.id == Run.conversation_id)
        .where(
            Conversation.project_id == project.id, Run.mode == "native", Run.question_id.in_(question_ids),
            Run.created_at >= _midnight(start), Run.created_at < _midnight(end),
        )
        .options(load_only(
            Run.id, Run.question_id, Run.engine_target, Run.created_at, Run.status, Run.metrics, Run.config,
            Run.citation_registry,
        ))
    ))
    kept, other = observe.in_mode(runs, project)
    pages = {normalize_url(str(url)) for url in experiment.target_pages or []}
    done = [run for run in kept if run.status == "completed" and run.metrics]
    texts: dict[uuid.UUID, str] = {}
    if pages and done:
        texts = dict(db.execute(
            select(Message.run_id, Message.content)
            .where(Message.run_id.in_([run.id for run in done]), Message.role == "assistant")
        ).all())

    out = Answers(other_setting=other)
    for run in kept:
        target = run.engine_target or ""
        if run.status in ACTIVE:
            out.waiting.setdefault(target, []).append(run.created_at)
    for run in done:
        row = {
            "visibility_share": float(run.metrics.get("visibility_share") or 0.0),
            "citation_rate": 1.0 if run.metrics.get("cited") else 0.0,
            "mention_rate": 1.0 if run.metrics.get("mentioned") else 0.0,
        }
        if pages:
            row.update(_narrowed(run, texts.get(run.id, ""), pages))
        day = run.created_at.astimezone(UTC).date()
        out.values.setdefault(run.engine_target or "", {}).setdefault(str(run.question_id), {}).setdefault(day, []).append(row)
    return out


def _span(ref: date) -> tuple[date, date]:
    """Every day any checkpoint of this reference date reads."""
    return ref - timedelta(days=BEFORE_DAYS), ref + timedelta(days=max(CHECKPOINTS))


def engine_targets(project: Project, found: Answers) -> list[str]:
    """The targets the project observes on, and any other that answered inside the span."""
    keys = list(observe.project_targets(project))
    for key in sorted(found.values):
        if key and key not in keys:
            keys.append(key)
    return keys


# ── Grading ───────────────────────────────────────────────────────────────────

def settled(queued: list[datetime], ref: date, days: int, now: datetime) -> bool:
    """Whether every answer queued inside the windows has arrived, or has been waited for long enough.
    `queued` holds when each of the target's unfinished runs was queued."""
    start, end = _midnight(ref - timedelta(days=BEFORE_DAYS)), due_at(ref, days)
    pending = any(start <= at < end for at in queued)
    return not pending or now >= end + timedelta(hours=settings.validate_grace_hours)


def grade(experiment: Experiment, ref: Reference, target: str, days: int, found: Answers) -> dict:
    """The fields of one Outcome. Call only for a checkpoint that is due and settled."""
    metric = graded_metric(target)
    spans = windows(ref.day, days)
    per_question = [
        (found.days(target, q, metric, *spans["before"]), found.days(target, q, metric, *spans["after"]))
        for q in experiment.question_ids
    ]
    result = stats.change(
        per_question, min_runs=settings.validate_min_runs, min_days=settings.validate_min_days,
        seed=(experiment.id.int + days) % (2**32),
    )
    before_runs, before_days = found.count(target, *spans["before"])
    after_runs, after_days = found.count(target, *spans["after"])
    observed = result.verdict != "no_verdict"
    moved = result.verdict == "supported"
    if not observed:
        outcome = "unobservable"
    elif moved:
        outcome = "verified" if ref.change is not None else "resolved_unattributed"
    else:
        outcome = "unchanged"
    has_rates = bool(before_runs and after_runs)

    def mean(values: list[float]) -> float | None:
        return sum(values) / len(values) if values else None

    questions = []
    for question_id, (earlier, later) in zip(experiment.question_ids, per_question, strict=True):
        was = [value for values in earlier.values() for value in values]
        now = [value for values in later.values() for value in values]
        questions.append({
            "question_id": question_id, "before_runs": len(was), "after_runs": len(now),
            "before": mean(was), "after": mean(now),
        })
    return {
        "metric": metric,
        "predicted": metric in supported_metrics(experiment),
        "grade": outcome,
        "reason": None if observed else (result.reason or None),
        "direction": None if not observed else "up" if moved else "down" if result.verdict == "not_supported" else "flat",
        "before_rate": result.baseline if has_rates else None,
        "after_rate": result.treatment if has_rates else None,
        "difference": result.difference if has_rates else None,
        "low": result.low, "high": result.high,
        "before_runs": before_runs, "after_runs": after_runs,
        "detail": {
            "before": {"start": spans["before"][0].isoformat(), "end": spans["before"][1].isoformat(), "days": before_days},
            "after": {"start": spans["after"][0].isoformat(), "end": spans["after"][1].isoformat(), "days": after_days},
            "questions": questions,
            "min_runs": settings.validate_min_runs, "min_days": settings.validate_min_days,
            "other_setting_runs": found.other_setting,
            "target_pages": [str(url) for url in experiment.target_pages or []],
            "interval": "days",
        },
    }


def _lock(db: Session, project_id: uuid.UUID) -> None:
    """One transaction at a time grades a project, so the worker and a person opening the page never race."""
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": f"validate:{project_id}"})


def _stored(db: Session, experiment_id: uuid.UUID) -> list[Outcome]:
    return list(db.scalars(
        select(Outcome).where(Outcome.experiment_id == experiment_id).order_by(Outcome.graded_at, Outcome.id)
    ))


def _answered_targets(db: Session, project: Project, experiment: Experiment, start: date, end: date) -> list[str]:
    """Targets with any live run for these Questions in the span, read without loading the runs."""
    found = db.scalars(
        select(Run.engine_target).join(Conversation, Conversation.id == Run.conversation_id)
        .where(
            Conversation.project_id == project.id, Run.mode == "native",
            Run.question_id.in_([uuid.UUID(q) for q in experiment.question_ids]),
            Run.created_at >= _midnight(start), Run.created_at < _midnight(end), Run.engine_target.is_not(None),
        ).distinct()
    )
    keys = list(observe.project_targets(project))
    return keys + sorted(key for key in found if key not in keys)


def grade_project(db: Session, project: Project, now: datetime) -> int:
    """Write the grade of every checkpoint that is due, settled and not yet graded. Returns how many."""
    _lock(db, project.id)
    written = 0
    for experiment in tracked(db, project.id):
        ref = reference(experiment, in_force(ledger(db, experiment.id)))
        due = [days for days in CHECKPOINTS if now >= due_at(ref.day, days)]
        if not due:
            continue
        graded = {(o.engine_target, o.checkpoint_days) for o in _stored(db, experiment.id) if o.track == ref.track}
        start, end = _span(ref.day)
        keys = _answered_targets(db, project, experiment, start, end)
        missing = [(key, days) for key in keys for days in due if (key, days) not in graded]
        if not missing:
            continue
        found = answers(db, project, experiment, start, end)
        for key, days in missing:
            if not settled(found.waiting.get(key, []), ref.day, days, now):
                continue
            # Someone else may have graded it in the meantime; the row that is there stays.
            done = db.scalar(
                pg_insert(Outcome).values(
                    id=uuid.uuid4(), project_id=project.id, experiment_id=experiment.id, engine_target=key,
                    checkpoint_days=days, track=ref.track,
                    shipped_change_id=ref.change.id if ref.change else None, reference_date=ref.day,
                    graded_at=now, **grade(experiment, ref, key, days, found),
                ).on_conflict_do_nothing(constraint="uq_outcome_checkpoint").returning(Outcome.id)
            )
            written += done is not None
    db.flush()
    return written


def grade_due(now: datetime | None = None) -> int:
    """Grade every project with a tracked Experiment. Called by the worker; asks no engine anything."""
    now = now or datetime.now(UTC)
    with session_scope() as db:
        project_ids = list(db.scalars(
            select(Experiment.project_id).join(Project, Project.id == Experiment.project_id)
            .where(Experiment.status == "finished", Project.archived_at.is_(None)).distinct()
        ))
    written = 0
    for project_id in project_ids:
        with session_scope() as db:
            project = db.get(Project, project_id)
            if project is not None:
                written += grade_project(db, project, now)
    return written


def grade_now(db: Session, user, project_id: uuid.UUID) -> dict:
    project = owned_project(db, project_id, user)
    return {"graded": grade_project(db, project, datetime.now(UTC))}


def tracked_question_ids(db: Session, project_id: uuid.UUID, now: datetime) -> set[str]:
    """Questions of Experiments whose last checkpoint has not passed. The schedule asks these first,
    so a daily run limit cuts other Questions before it cuts a comparison in progress."""
    out: set[str] = set()
    for experiment in tracked(db, project_id):
        ref = reference(experiment, in_force(ledger(db, experiment.id)))
        if now < due_at(ref.day, max(CHECKPOINTS)):
            out.update(experiment.question_ids)
    return out


# ── Recording what was shipped ────────────────────────────────────────────────

def _change_view(row: ShippedChange | None) -> dict | None:
    if row is None:
        return None
    return {
        "id": str(row.id), "kind": row.kind, "url": row.url, "applied_on": row.applied_on,
        "note": row.note, "created_at": row.created_at,
    }


def record_change(db: Session, user, experiment_id: uuid.UUID, url: str, applied_on: date, note: str) -> dict:
    experiment = owned_experiment(db, experiment_id, user)
    if not is_tracked(experiment):
        raise HTTPException(409, "experiment_not_supported")
    url = url.strip()
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname or len(url) > 2000:
        raise HTTPException(422, "url_invalid")
    today = datetime.now(UTC).date()
    if applied_on > today + timedelta(days=1):      # a day of slack: "today" east of UTC is tomorrow here
        raise HTTPException(422, "date_in_future")
    if applied_on < today - timedelta(days=MAX_AGE_DAYS):
        raise HTTPException(422, "date_too_old")
    _lock(db, experiment.project_id)
    current = in_force(ledger(db, experiment.id))
    if current is not None and (current.url, current.applied_on) == (url, applied_on):
        raise HTTPException(409, "shipped_change_unchanged")
    row = ShippedChange(
        project_id=experiment.project_id, experiment_id=experiment.id, kind="shipped", url=url,
        applied_on=applied_on, note=" ".join(note.split())[:1000], created_by=user.id,
        created_at=datetime.now(UTC),
    )
    db.add(row)
    db.flush()
    return _change_view(row)


def withdraw_change(db: Session, user, experiment_id: uuid.UUID, note: str) -> dict:
    experiment = owned_experiment(db, experiment_id, user)
    _lock(db, experiment.project_id)
    if in_force(ledger(db, experiment.id)) is None:
        raise HTTPException(409, "no_shipped_change")
    row = ShippedChange(
        project_id=experiment.project_id, experiment_id=experiment.id, kind="withdrawn",
        note=" ".join(note.split())[:1000], created_by=user.id, created_at=datetime.now(UTC),
    )
    db.add(row)
    db.flush()
    return _change_view(row)


# ── What the screens read ─────────────────────────────────────────────────────

def _target_view(key: str) -> dict:
    target = registry.get(key)
    return {
        "key": key, "engine": target.engine if target else key, "label": target.label if target else key,
        "metric": graded_metric(key),
    }


def _schedule(db: Session, project: Project, question_count: int) -> dict:
    keys = observe.project_targets(project)
    return {
        "enabled": project.schedule_enabled, "k": project.observe_k, "targets": keys,
        "next_observation_at": project.next_observation_at, "daily_run_cap": project.daily_run_cap,
        "search_forced": bool(project.observe_force_search),
        # What tracking these Questions asks for each day while the schedule is on.
        "runs_per_day": question_count * len(keys) * project.observe_k,
        # What the schedule queues each day once it is on: it asks every accepted Question,
        # these first, so this is what switching it on spends.
        "project_runs_per_day": len(observe.accepted_questions(db, project.id)) * len(keys) * project.observe_k,
    }


def _cell(stored: Outcome | None, ref: date, days: int, now: datetime, queued: list[datetime]) -> dict:
    due = due_at(ref, days)
    if stored is not None:
        return {
            "days": days, "due_on": due.date(), "state": "graded", "grade": stored.grade, "reason": stored.reason,
            "direction": stored.direction, "metric": stored.metric, "predicted": stored.predicted,
            "before_rate": stored.before_rate, "after_rate": stored.after_rate, "difference": stored.difference,
            "low": stored.low, "high": stored.high, "before_runs": stored.before_runs, "after_runs": stored.after_runs,
            "graded_at": stored.graded_at, "detail": stored.detail,
        }
    if now < due:
        left = (due.date() - now.date()).days
        return {"days": days, "due_on": due.date(), "state": "waiting", "days_left": max(left, 1)}
    # Due, and either the last answers are still coming in or the grade has not been written yet.
    return {"days": days, "due_on": due.date(), "state": "due" if settled(queued, ref, days, now) else "settling"}


def _cells(db: Session, project: Project, experiment: Experiment, ref: Reference, now: datetime) -> tuple[list[str], dict[str, list[dict]]]:
    stored = {(o.engine_target, o.checkpoint_days): o for o in _stored(db, experiment.id) if o.track == ref.track}
    start, end = _span(ref.day)
    keys = _answered_targets(db, project, experiment, start, end)
    for key, _ in stored:
        if key not in keys:
            keys.append(key)
    # Unfinished runs, read without loading them. Runs made under the other search setting can be
    # among them; at worst a checkpoint then shows as settling until the worker grades it.
    queued: dict[str, list[datetime]] = {}
    for key, at in db.execute(
        select(Run.engine_target, Run.created_at).join(Conversation, Conversation.id == Run.conversation_id)
        .where(
            Conversation.project_id == project.id, Run.mode == "native", Run.status.in_(ACTIVE),
            Run.question_id.in_([uuid.UUID(q) for q in experiment.question_ids]),
            Run.created_at >= _midnight(start), Run.created_at < _midnight(end),
        )
    ):
        queued.setdefault(key or "", []).append(at)
    return keys, {
        key: [_cell(stored.get((key, days)), ref.day, days, now, queued.get(key, [])) for days in CHECKPOINTS]
        for key in keys
    }


def _row(db: Session, project: Project, experiment: Experiment, now: datetime) -> dict:
    ref = reference(experiment, in_force(ledger(db, experiment.id)))
    keys, cells = _cells(db, project, experiment, ref, now)
    return {
        "id": str(experiment.id), "name": experiment.name, "finished_at": experiment.finished_at,
        "questions": len(experiment.question_ids),
        "prediction": prediction(experiment), "supported_metrics": sorted(supported_metrics(experiment)),
        "shipped_change": _change_view(ref.change), "reference_date": ref.day, "track": ref.track,
        "targets": keys, "cells": cells,
    }


def hit_rate(rows: list[dict], keys: list[str]) -> list[dict]:
    """Per engine target: of the Experiments with a shipped change on record whose 28-day checkpoint
    was graded on a metric the Experiment found supported, how many were verified."""
    out = []
    for key in keys:
        verified = judged = unobservable = waiting = 0
        for row in rows:
            if row["shipped_change"] is None or graded_metric(key) not in row["supported_metrics"]:
                continue
            if key not in row["cells"]:
                # The engine is listed because another Experiment was followed on it. This one never
                # was, so it has no checkpoint there to wait for.
                continue
            last = next((cell for cell in row["cells"].get(key, []) if cell["days"] == max(CHECKPOINTS)), None)
            if last is None or last["state"] != "graded":
                waiting += 1
            elif last["grade"] == "unobservable":
                unobservable += 1
            else:
                judged += 1
                verified += last["grade"] == "verified"
        out.append({**_target_view(key), "verified": verified, "judged": judged, "unobservable": unobservable, "waiting": waiting})
    return out


def overview(db: Session, user, project_id: uuid.UUID, now: datetime | None = None) -> dict:
    project = owned_project(db, project_id, user)
    return _overview(db, project, now or datetime.now(UTC))


def _overview(db: Session, project: Project, now: datetime) -> dict:
    experiments = tracked(db, project.id)
    rows = [_row(db, project, experiment, now) for experiment in experiments]
    for experiment, row in zip(experiments, rows, strict=True):
        # The live rate per day on the metric each engine is graded on, for the small trend beside its grades.
        start, end = _span(row["reference_date"])
        found = answers(db, project, experiment, start, min(end, now.date() + timedelta(days=1)))
        row["trend_start"], row["trend_end"] = start, end
        row["trend"] = {
            key: [{"date": p["date"], "runs": p["runs"], "value": p[graded_metric(key)]} for p in _trend(found, key, start, end)]
            for key in row["targets"]
        }
    keys = list(observe.project_targets(project))
    for row in rows:
        keys += [key for key in row["targets"] if key not in keys]
    tracked_questions = {q for experiment in experiments for q in experiment.question_ids}
    return {
        "project_id": str(project.id),
        "targets": [_target_view(key) for key in keys],
        "hit_rate": hit_rate(rows, keys),
        "experiments": rows,
        "schedule": _schedule(db, project, len(tracked_questions)),
        # Checkpoints whose day has come and that have no grade yet: the page asks for them to be graded.
        "due": sum(1 for row in rows for cells in row["cells"].values() for cell in cells if cell["state"] == "due"),
        "checkpoints": list(CHECKPOINTS), "before_days": BEFORE_DAYS, "after_days": AFTER_DAYS,
    }


def awaiting(db: Session, project: Project, now: datetime) -> dict:
    """For Home: tracked Experiments, how many still have a checkpoint to come, and how many have no change on record."""
    rows = [_row(db, project, experiment, now) for experiment in tracked(db, project.id)]
    return {
        "tracked": len(rows),
        "awaiting": sum(
            1 for row in rows
            if any(cell["state"] != "graded" for cells in row["cells"].values() for cell in cells) or not row["cells"]
        ),
        "unrecorded": [{"experiment_id": row["id"], "name": row["name"]} for row in rows if row["shipped_change"] is None],
    }


def _trend(found: Answers, target: str, start: date, end: date) -> list[dict]:
    """Rates per UTC day over every Question of the Experiment, oldest first. Days with no answer are left out."""
    by_day: dict[date, list[dict]] = {}
    for per_day in found.values.get(target, {}).values():
        for day, rows in per_day.items():
            if start <= day < end:
                by_day.setdefault(day, []).extend(rows)
    return [
        {"date": day, "runs": len(rows), **{metric: sum(row[metric] for row in rows) / len(rows) for metric in SERIES}}
        for day, rows in sorted(by_day.items())
    ]


def coverage(found: Answers, experiment: Experiment, target: str, ref: date) -> dict:
    """Whether the 14 days before a reference date hold enough answers to grade against."""
    start, end = windows(ref, CHECKPOINTS[0])["before"]
    runs, days = found.count(target, start, end)
    metric = graded_metric(target)
    short = sum(
        1 for q in experiment.question_ids
        if sum(map(len, found.days(target, q, metric, start, end).values())) < settings.validate_min_runs
    )
    return {
        "start": start, "end": end, "runs": runs, "days": days, "questions_short": short,
        "enough": bool(runs) and days >= settings.validate_min_days and short == 0,
    }


def detail(db: Session, user, experiment_id: uuid.UUID, now: datetime | None = None) -> dict:
    experiment = owned_experiment(db, experiment_id, user)
    project = owned_project(db, experiment.project_id, user)
    return _detail(db, project, experiment, now or datetime.now(UTC))


def _detail(db: Session, project: Project, experiment: Experiment, now: datetime) -> dict:
    if not is_tracked(experiment):
        raise HTTPException(409, "experiment_not_supported")
    records = ledger(db, experiment.id)
    ref = reference(experiment, in_force(records))
    keys, cells = _cells(db, project, experiment, ref, now)
    start, end = _span(ref.day)
    found = answers(db, project, experiment, start, min(end, now.date() + timedelta(days=1)))
    texts = dict(db.execute(
        select(Question.id, Question.text).where(Question.id.in_([uuid.UUID(q) for q in experiment.question_ids]))
    ).all())
    supported = supported_metrics(experiment)
    earlier = [o for o in _stored(db, experiment.id) if o.track != ref.track]
    return {
        "experiment": {
            "id": str(experiment.id), "project_id": str(project.id), "name": experiment.name,
            "hypothesis": experiment.hypothesis, "finished_at": experiment.finished_at,
            "questions": [{"id": q, "text": texts.get(uuid.UUID(q), "")} for q in experiment.question_ids],
            "target_pages": [str(url) for url in experiment.target_pages or []],
        },
        "prediction": prediction(experiment), "supported_metrics": sorted(supported),
        "shipped_change": _change_view(ref.change), "reference_date": ref.day, "track": ref.track,
        "ledger": [_change_view(row) for row in reversed(records)],
        "schedule": _schedule(db, project, len(experiment.question_ids)),
        "targets": [
            {
                **_target_view(key), "predicted": graded_metric(key) in supported,
                "checkpoints": cells[key],
                "coverage": coverage(found, experiment, key, ref.day),
                "trend": _trend(found, key, start, end),
            }
            for key in keys
        ],
        "other_setting_runs": found.other_setting,
        "earlier_grades": [
            {
                "target": o.engine_target, "engine": _target_view(o.engine_target)["engine"], "days": o.checkpoint_days,
                "reference_date": o.reference_date, "attributed": o.shipped_change_id is not None,
                "grade": o.grade, "metric": o.metric, "difference": o.difference, "graded_at": o.graded_at,
            }
            for o in reversed(earlier)
        ],
        "due": sum(1 for per in cells.values() for cell in per if cell["state"] == "due"),
        "checkpoints": list(CHECKPOINTS), "before_days": BEFORE_DAYS, "after_days": AFTER_DAYS,
        "min_runs": settings.validate_min_runs, "min_days": settings.validate_min_days,
    }


def tracking(db: Session, user, experiment_id: uuid.UUID, applied_on: date | None) -> dict:
    """Before a change is recorded: would the 14 days before this date be enough to grade against?"""
    experiment = owned_experiment(db, experiment_id, user)
    project = owned_project(db, experiment.project_id, user)
    if not is_tracked(experiment):
        raise HTTPException(409, "experiment_not_supported")
    today = datetime.now(UTC).date()
    ref = applied_on or today
    found = answers(db, project, experiment, ref - timedelta(days=BEFORE_DAYS), ref)
    keys = engine_targets(project, found)
    return {
        "applied_on": ref,
        "schedule": _schedule(db, project, len(experiment.question_ids)),
        "targets": [{**_target_view(key), "coverage": coverage(found, experiment, key, ref)} for key in keys],
        "first_checkpoint_on": ref + timedelta(days=CHECKPOINTS[0]),
        "min_runs": settings.validate_min_runs, "min_days": settings.validate_min_days,
        "before_days": BEFORE_DAYS,
    }

