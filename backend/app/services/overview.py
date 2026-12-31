"""Project-wide views built from observations: sources, the home summary, and how
far an experiment's simulated baseline matches what real engines cite."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.discover.searches import offered
from backend.app.measure.identity import host_of, normalize_url
from backend.app.models import (
    Competitor,
    Conversation,
    Experiment,
    ExperimentSearchPin,
    Offering,
    Pathway,
    Project,
    Question,
    Run,
    RunMention,
    RunQuery,
    RunRawOutput,
    SourceObservation,
    World,
    WorldSearchCache,
)
from backend.app.observe import targets as registry
from backend.app.observe.runner import project_brands
from backend.app.services import observe, sites
from backend.app.services.ownership import owned_experiment, owned_project, owned_run

MAX_DOMAINS = 100
MAX_PAGES = 200
QUESTIONS_PER_ROW = 5
RANGES = (7, 30, 90)
MAX_SUGGESTED_PAGES = 500


def _question_refs(ids: set[str], texts: dict[str, str]) -> dict:
    known = sorted((texts[i], i) for i in ids if i in texts)
    return {
        "question_count": len(known),
        "questions": [{"id": i, "text": text} for text, i in known[:QUESTIONS_PER_ROW]],
    }


def project_sources(db: Session, user, project_id: uuid.UUID, days: int | None) -> dict:
    """Every domain and page real engines retrieved or cited for the project's Questions.

    Counts are runs, not occurrences: a page cited three times in one answer counts once.
    """
    project = owned_project(db, project_id, user)
    runs, other_mode = observe.in_mode(observe.native_runs(db, project_id=project.id), project)
    done = [r for r in runs if r.status == "completed"]
    if days is not None:
        since = datetime.now(UTC) - timedelta(days=days)
        done = [r for r in done if r.created_at >= since]
    question_of = {r.id: str(r.question_id) for r in done}
    texts = {str(q.id): q.text for q in db.scalars(select(Question).where(Question.project_id == project.id))}

    pages: dict[str, dict] = {}
    domains: dict[str, dict] = {}
    if done:
        rows = db.scalars(select(SourceObservation).where(SourceObservation.run_id.in_(list(question_of))))
        for row in rows:
            host = host_of(row.url)
            if not host:
                continue
            page = pages.setdefault(row.url, {
                "url": row.url, "title": row.title, "domain": host, "domain_class": row.domain_class,
                "retrieved": set(), "cited": set(), "question_ids": set(),
            })
            domain = domains.setdefault(host, {
                "domain": host, "domain_class": row.domain_class,
                "retrieved": set(), "cited": set(), "question_ids": set(), "urls": set(),
            })
            for entry in (page, domain):
                entry["retrieved"].add(row.run_id)
                if row.cited:
                    entry["cited"].add(row.run_id)
                    entry["question_ids"].add(question_of[row.run_id])
            domain["urls"].add(row.url)

    reach = sites.reader(db, project.id)

    def finish(entry: dict) -> dict:
        out = {k: v for k, v in entry.items() if k not in ("retrieved", "cited", "question_ids", "urls")}
        # Whether a mention could be had there: only a third party's site carries a label.
        label = reach(entry["domain"], entry["domain_class"])
        out["reach"], out["reach_source"] = (label["reach"], label["source"]) if label else (None, None)
        # Why it carries that label, and the Competitor whose name it has, when that is why.
        out["reach_reason"] = (label.get("reason") or None) if label else None
        out["reach_competitor"] = label.get("competitor") if label else None
        out["question_ids"] = sorted(entry["question_ids"])
        out["retrieved_runs"] = len(entry["retrieved"])
        out["cited_runs"] = len(entry["cited"])
        # The Questions whose answers cited this source.
        out.update(_question_refs(entry["question_ids"], texts))
        if "urls" in entry:
            out["pages"] = len(entry["urls"])
        return out

    def ordered(entries: dict[str, dict], key: str, limit: int) -> list[dict]:
        rows = sorted((finish(e) for e in entries.values()), key=lambda r: (-r["cited_runs"], -r["retrieved_runs"], r[key]))
        return rows[:limit]

    by_class = {"own": 0, "competitor": 0, "third_party": 0}
    for entry in domains.values():
        if entry["cited"] and entry["domain_class"] in by_class:
            by_class[entry["domain_class"]] += 1
    return {
        "days": days,
        "runs": len(done),
        "other_mode_runs": other_mode,
        "search_forced": bool(project.observe_force_search),
        "domain_count": len(domains), "page_count": len(pages),
        "cited_domains_by_class": by_class,
        "domains": ordered(domains, "domain", MAX_DOMAINS),
        "pages": ordered(pages, "url", MAX_PAGES),
    }


def _simulated_listings(db: Session, project_id: uuid.UUID) -> dict[str, dict]:
    """How the simulated engine's own searches list each page: the latest raw result per page,
    before any rule. Results a person typed in by hand are left out."""
    stored = [
        *db.execute(select(WorldSearchCache.results, WorldSearchCache.created_at).join(World, World.id == WorldSearchCache.world_id)
                    .where(World.project_id == project_id, WorldSearchCache.source != "manual")),
        *db.execute(select(ExperimentSearchPin.results, ExperimentSearchPin.created_at)
                    .join(Experiment, Experiment.id == ExperimentSearchPin.experiment_id).where(Experiment.project_id == project_id)),
    ]
    listings: dict[str, dict] = {}
    for results, seen_at in sorted(stored, key=lambda row: row[1]):
        for result in results or []:
            url, title, snippet = result.get("url") or "", result.get("title") or "", result.get("snippet") or ""
            if url and (title or snippet):
                listings[normalize_url(url)] = {"title": title, "snippet": snippet, "seen_at": seen_at}
    return listings


def change_suggestions(db: Session, user, project_id: uuid.UUID) -> dict:
    """The pages a change could be about: every page real engines cited, and the project's own.

    A page of the project's own is listed when an engine was shown it, cited or not, and when an
    Offering lists it: the page that was found and not cited is the one most worth rewording.
    Each page carries the Questions whose answers cited it (for an own page, the ones it was shown
    for), so that a list can be narrowed to the Questions under test, and a third party's page
    carries whether a mention could be had there. Real engines report no snippet, so `listing` is
    how the simulated engine's own search lists the page, when it has.
    """
    project = owned_project(db, project_id, user)
    runs = {r.id: r for r in observe.native_runs(db, project_id=project.id) if r.status == "completed"}
    pages: dict[str, dict] = {}

    def page_of(url: str, domain_class: str | None) -> dict:
        return pages.setdefault(normalize_url(url), {
            "url": url, "title": "", "domain_class": domain_class, "cited": set(), "last_seen": None, "question_ids": set(),
        })

    if runs:
        rows = db.execute(
            select(SourceObservation.run_id, SourceObservation.url, SourceObservation.title, SourceObservation.domain_class, SourceObservation.cited)
            .where(SourceObservation.run_id.in_(list(runs)))
        ).all()
        # Oldest first, so that the latest title an engine gave a page is the one kept.
        for run_id, url, title, domain_class, cited in sorted(rows, key=lambda row: (runs[row[0]].created_at, str(row[0]))):
            if not host_of(url) or not (cited or domain_class == "own"):
                continue
            page = page_of(url, domain_class)
            page["title"] = title or page["title"]
            page["last_seen"] = runs[run_id].created_at
            page["question_ids"].add(str(runs[run_id].question_id))
            if cited:
                page["cited"].add(run_id)
    for (listed,) in db.execute(select(Offering.page_urls).where(Offering.project_id == project.id, Offering.archived_at.is_(None))):
        for url in listed or []:
            if host_of(url):
                page_of(url, "own")

    listings = _simulated_listings(db, project.id)
    reach = sites.reader(db, project.id)
    order = {"own": 0, "competitor": 1}
    ranked = sorted(pages.items(), key=lambda item: (order.get(item[1]["domain_class"], 2), -len(item[1]["cited"]), item[1]["url"]))

    def out(key: str, page: dict) -> dict:
        host = host_of(page["url"])
        label = reach(host, page["domain_class"])
        return {
            "url": page["url"], "title": page["title"], "host": host, "domain_class": page["domain_class"] or "third_party",
            "cited_runs": len(page["cited"]), "last_seen": page["last_seen"], "question_ids": sorted(page["question_ids"]),
            "reach": label["reach"] if label else None, "listing": listings.get(key),
        }

    return {
        "site": f"https://{host_of(project.website_url)}" if host_of(project.website_url) else "",
        "pages": [out(key, page) for key, page in ranked[:MAX_SUGGESTED_PAGES]],
    }


def project_home(db: Session, user, project_id: uuid.UUID) -> dict:
    """The loop so far as counts, today's use of the run limit, and what is waiting for the person."""
    project = owned_project(db, project_id, user)
    questions = observe.accepted_questions(db, project.id)
    every = observe.native_runs(db, project_id=project.id)
    runs, _ = observe.in_mode(every, project)
    by_question: dict[str, list[Run]] = {}
    for run in runs:
        by_question.setdefault(str(run.question_id), []).append(run)
    asked_at_all = {str(run.question_id) for run in every}
    tracked = {str(q.id) for q in questions}
    competitors = db.scalar(select(func.count(Competitor.id)).where(
        Competitor.project_id == project.id, Competitor.archived_at.is_(None),
    )) or 0
    rated = {qid: observe.rates(rows, rivals=bool(competitors)) for qid, rows in by_question.items() if qid in tracked}
    observed = [qid for qid, r in rated.items() if r["runs"]]
    # Open ground: no competitor named or cited in any completed run of the Question.
    open_ground = [qid for qid in observed if rated[qid]["openness"] == 1.0] if competitors else None

    experiments = list(db.scalars(
        select(Experiment).where(Experiment.project_id == project.id).order_by(Experiment.created_at.desc())
    ))
    by_status: dict[str, int] = {}
    for experiment in experiments:
        by_status[experiment.status] = by_status.get(experiment.status, 0) + 1

    midnight = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    today = [r for r in every if r.created_at >= midnight]
    costs = [float(r.cost) for r in today if r.cost is not None]
    failed_today: dict[str, int] = {}
    for run in today:
        if run.status == "failed":
            key = run.error_category or "unknown"
            failed_today[key] = failed_today.get(key, 0) + 1
    active = sum(1 for r in runs if r.status in ("queued", "running"))
    engines = [t for t in registry.TARGETS.values() if registry.configured(t)]

    candidates = db.scalar(select(func.count(Question.id)).where(
        Question.project_id == project.id, Question.archived_at.is_(None), Question.status == "candidate", offered(),
    )) or 0

    waiting: list[dict] = []

    def wait(kind: str, **fields) -> None:
        waiting.append({"kind": kind, **fields})

    if not questions:
        wait("add_questions")
    if candidates:
        wait("review_candidates", count=candidates)
    # Accepted Questions with no Need are in no Pathway. Ones a person said express none are left alone.
    from backend.app.services import needs

    loose = needs.waiting_for_a_person(db, project.id)
    if loose:
        wait("choose_needs", count=loose)
    if not engines:
        wait("no_engine_key")
    never = len(tracked - asked_at_all)
    # Asked before, but only under the other search setting, so no figure shows for them now.
    other_setting_only = len([qid for qid in tracked & asked_at_all if not by_question.get(qid)])
    if questions and engines and never:
        wait("observe_questions", count=never)
    if questions and engines and other_setting_only:
        wait("observe_again", count=other_setting_only)
    if questions and not competitors:
        wait("add_competitors")
    for category, count in sorted(failed_today.items()):
        wait("observation_failures", count=count, category=category)
    for experiment in experiments:
        if experiment.status == "draft":
            wait("start_experiment", experiment_id=str(experiment.id), name=experiment.name)
        elif experiment.status == "finished" and experiment.finished_at and \
                experiment.finished_at >= datetime.now(UTC) - timedelta(days=14):
            wait("read_result", experiment_id=str(experiment.id), name=experiment.name, verdict=experiment.verdict)

    from backend.app.services import validate

    outcomes = validate.awaiting(db, project, datetime.now(UTC))
    for row in outcomes["unrecorded"]:
        wait("record_shipped_change", experiment_id=row["experiment_id"], name=row["name"])
    if outcomes["awaiting"] and not project.schedule_enabled:
        # Grades are read from daily observations; with the schedule off there will be none to read.
        wait("schedule_off_while_tracking", count=outcomes["awaiting"])

    return {
        "project_id": str(project.id), "name": project.name,
        "questions": {
            "tracked": len(questions), "observed": len(observed), "candidates": candidates,
            "observed_other_setting_only": other_setting_only,
            "open_ground": len(open_ground) if open_ground is not None else None,
            "competitors": competitors,
        },
        "pathways": db.scalar(select(func.count(Pathway.id)).where(
            Pathway.project_id == project.id, Pathway.active, Pathway.status == "open")) or 0,
        "outcomes": {"tracked": outcomes["tracked"], "awaiting": outcomes["awaiting"]},
        "experiments": {
            "draft": by_status.get("draft", 0), "running": by_status.get("running", 0),
            "finished": by_status.get("finished", 0) + by_status.get("stopped", 0),
        },
        "observation": {
            "engines": [t.engine for t in engines],
            "active_runs": active,
            "runs_today": len(today), "daily_run_cap": project.daily_run_cap,
            "cost_today": round(sum(costs), 4) if costs else None,
            "runs_without_cost_today": len([r for r in today if r.status == "completed" and r.cost is None]),
            "schedule_enabled": project.schedule_enabled, "next_observation_at": project.next_observation_at,
            "search_forced": bool(project.observe_force_search),
        },
        "waiting": waiting,
    }


def experiment_calibration(db: Session, user, experiment_id: uuid.UUID) -> dict:
    """Per Question of an experiment: the domains its simulated baseline cited against
    the domains real engines cited, as shared over either. Reported, never thresholded."""
    experiment = owned_experiment(db, experiment_id, user)
    project = db.get(Project, experiment.project_id)
    texts = {str(q.id): q.text for q in db.scalars(select(Question).where(Question.project_id == experiment.project_id))}
    rows = []
    for qid in [str(q) for q in experiment.question_ids or []]:
        question_id = uuid.UUID(qid)
        baseline = list(db.scalars(select(Run.id).where(
            Run.experiment_id == experiment.id, Run.question_id == question_id,
            Run.condition == "baseline", Run.status == "completed",
        )))
        live, _ = observe.in_mode(observe.native_runs(db, question_id=question_id), project)
        live_ids = [r.id for r in live if r.status == "completed"]
        simulated_hosts = observe.cited_hosts(db, baseline)
        live_hosts = observe.cited_hosts(db, live_ids)
        union = simulated_hosts | live_hosts
        measurable = bool(baseline and live_hosts and simulated_hosts)
        rows.append({
            "question_id": qid, "text": texts.get(qid, ""),
            "baseline_runs": len(baseline), "live_runs": len(live_ids),
            "overlap": len(simulated_hosts & live_hosts) / len(union) if measurable else None,
            "shared": sorted(simulated_hosts & live_hosts) if measurable else [],
            # The two one-sided views: how many of each side's cited domains the other side also cited.
            "live_domains": len(live_hosts), "simulated_domains": len(simulated_hosts),
            "live_also_simulated": len(simulated_hosts & live_hosts) / len(live_hosts) if measurable else None,
            "missing": (
                None if measurable
                else "no_baseline_runs" if not baseline
                else "not_observed" if not live_ids
                else "engine_cited_nothing" if not live_hosts
                else "simulator_cited_nothing"
            ),
        })
    measured = [r["overlap"] for r in rows if r["overlap"] is not None]
    covered = [r["live_also_simulated"] for r in rows if r["live_also_simulated"] is not None]
    return {
        "experiment_id": str(experiment.id),
        "questions": rows,
        "measured_questions": len(measured),
        "overlap": sum(measured) / len(measured) if measured else None,
        # Mean share of the real engines' cited domains that the simulated baseline cited too.
        "live_also_simulated": sum(covered) / len(covered) if covered else None,
    }


def run_counts(db: Session, hours: int = 24) -> dict:
    """Runs created in the last `hours`, by status, and the failed ones by cause. For operators."""
    since = datetime.now(UTC) - timedelta(hours=hours)
    by_status: dict[str, int] = {}
    failures: dict[str, int] = {}
    by_mode: dict[str, int] = {}
    for status, mode, category, count in db.execute(
        select(Run.status, Run.mode, Run.error_category, func.count(Run.id))
        .where(Run.created_at >= since).group_by(Run.status, Run.mode, Run.error_category)
    ):
        by_status[status] = by_status.get(status, 0) + count
        kind = "observation" if mode == "native" else "simulated"
        by_mode[kind] = by_mode.get(kind, 0) + count
        if status == "failed":
            key = category or "unknown"
            failures[key] = failures.get(key, 0) + count
    return {
        "hours": hours, "total": sum(by_status.values()),
        "by_status": dict(sorted(by_status.items())), "by_kind": dict(sorted(by_mode.items())),
        "failures": dict(sorted(failures.items())),
    }


def run_observation(db: Session, user, run_id: uuid.UUID, *, with_raw: bool = False) -> dict:
    """What one observation run holds beyond its answer: the engine's searches, who was
    named, every source with its owner, and on request the provider's response as stored."""
    run = owned_run(db, run_id, user)
    if run.mode != "native":
        raise HTTPException(404, "not_an_observation")
    conversation = db.get(Conversation, run.conversation_id)
    project = db.get(Project, conversation.project_id)
    target = registry.get(run.engine_target or "")
    names = {f"{b.kind}:{b.name}": b.names for b in project_brands(db, project)}
    stored = db.scalar(select(RunRawOutput).where(RunRawOutput.run_id == run.id))
    metrics = run.metrics or {}
    reach = sites.reader(db, project.id)
    out = {
        "run_id": str(run.id), "status": run.status,
        "target": run.engine_target, "label": target.label if target else run.engine_target,
        "model": (run.config or {}).get("model"), "forced_search": bool(metrics.get("forced_search")),
        "extractor_version": stored.extractor_version if stored else None,
        "received_at": stored.created_at if stored else None,
        "queries": list(db.scalars(select(RunQuery.query).where(RunQuery.run_id == run.id).order_by(RunQuery.position))),
        "mentions": [
            {"kind": m.kind, "name": m.name, "position": m.position,
             "names": [n for n in names.get(f"{m.kind}:{m.name}", [m.name]) if n and n.strip()]}
            for m in db.scalars(select(RunMention).where(RunMention.run_id == run.id).order_by(RunMention.position))
        ],
        "mention_checks": metrics.get("mention_checks") or [],
        "sources": [
            {"number": s.citation_number, "url": s.url, "title": s.title, "domain_class": s.domain_class,
             "reach": (reach(host_of(s.url), s.domain_class) or {}).get("reach"),
             "cited": s.cited, "retrieved_by": s.retrieved_by}
            for s in db.scalars(
                select(SourceObservation).where(SourceObservation.run_id == run.id)
                .order_by(SourceObservation.cited.desc(), SourceObservation.citation_number)
            )
        ],
        "has_raw": stored is not None,
    }
    if with_raw:
        out["raw"] = stored.raw if stored else None
    return out
