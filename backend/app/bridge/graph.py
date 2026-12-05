"""Building a project's graph and reading Pathways off it.

Everything here is computed from stored rows; no model is called and nothing is
fetched. The graph is rebuilt whole, in one transaction:

- Need to Offering: an Offering the Need was derived from, or one a person linked.
  The similarity of their texts is stored and is the Pathway's relevance. It does
  not decide the link: on real data no threshold told the right Offering from the
  others.
- Need to Question: the Question was written for the Need, a person assigned it,
  or it was mined from a Question that has the Need.
- Question to query, query to source, answer to source: what live engines did in
  the Observations of the last ``settings.bridge_window_days`` days, per engine
  target, with the number of runs that showed the edge and the latest of them.

A Pathway is a Need, one of its Offerings, and at least one accepted Question of
the Need that some engine answered without citing the project in any run.
"""
from __future__ import annotations

import hashlib
import logging
import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

import numpy as np
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.app.db import session_scope
from backend.app.discover.similar import lock_project
from backend.app.measure.identity import normalize_query, normalize_url
from backend.app.models import (
    Competitor,
    Conversation,
    GraphEdge,
    Need,
    NeedOffering,
    Offering,
    Pathway,
    Project,
    Question,
    Run,
    RunQuery,
    SourceObservation,
)
from backend.app.services import embeddings

logger = logging.getLogger(__name__)

NO_PAGE, NOT_RETRIEVED, RETRIEVED_NOT_CITED = "no_page", "not_retrieved", "retrieved_not_cited"
GAPS = (NO_PAGE, NOT_RETRIEVED, RETRIEVED_NOT_CITED)      # in the order an answer is built: page, search, citation
CHUNK = 500
SHOWN = 6                                                 # queries and sources listed per engine in a Pathway


@dataclass
class Seen:
    """One thing an engine did for a Question (a search, a page it retrieved, a page it cited)."""
    runs: set = field(default_factory=set)
    latest: uuid.UUID | None = None
    cited: set = field(default_factory=set)
    title: str = ""
    snippet: str = ""
    owner: str = ""

    def add(self, run_id: uuid.UUID) -> None:
        if not self.runs:
            self.latest = run_id            # runs are read newest first
        self.runs.add(run_id)


@dataclass
class Pair:
    """A Question on one engine target, over the Observations in the window."""
    runs: int = 0
    cited: int = 0
    rival: int = 0
    latest: uuid.UUID | None = None
    queries: dict[str, Seen] = field(default_factory=dict)
    retrieved: dict[tuple[str, str], Seen] = field(default_factory=dict)      # (query, url)
    cited_sources: dict[str, Seen] = field(default_factory=dict)
    own: dict[str, Seen] = field(default_factory=dict)                        # the project's pages it retrieved


def window_start() -> datetime:
    return datetime.now(UTC) - timedelta(days=settings.bridge_window_days)


def _observed_runs(db: Session, project: Project) -> list[Run]:
    from backend.app.services import observe

    since = window_start()
    runs = [r for r in observe.native_runs(db, project_id=project.id)
            if r.status == "completed" and r.metrics and r.created_at >= since]
    return observe.in_mode(runs, project)[0]


def _pairs(db: Session, runs: list[Run]) -> dict[tuple[uuid.UUID, str], Pair]:
    pairs: dict[tuple[uuid.UUID, str], Pair] = {}
    by_id: dict[uuid.UUID, Pair] = {}
    for run in runs:                                      # newest first
        pair = pairs.setdefault((run.question_id, run.engine_target or ""), Pair())
        pair.runs += 1
        pair.cited += bool(run.metrics.get("cited"))
        pair.rival += bool(run.metrics.get("competitor_mentioned") or run.metrics.get("competitor_cited"))
        pair.latest = pair.latest or run.id
        by_id[run.id] = pair
    ids = [run.id for run in runs]
    for start in range(0, len(ids), CHUNK):
        chunk = ids[start:start + CHUNK]
        for run_id, query in db.execute(select(RunQuery.run_id, RunQuery.query).where(RunQuery.run_id.in_(chunk))):
            key = normalize_query(query)
            if key:
                by_id[run_id].queries.setdefault(key, Seen()).add(run_id)
        rows = db.execute(select(
            SourceObservation.run_id, SourceObservation.url, SourceObservation.title, SourceObservation.snippet,
            SourceObservation.cited, SourceObservation.domain_class, SourceObservation.retrieved_by,
        ).where(SourceObservation.run_id.in_(chunk)))
        for run_id, url, title, snippet, cited, owner, retrieved_by in rows:
            pair, url = by_id[run_id], normalize_url(url)
            if not url:
                continue
            seen = []
            if retrieved_by and normalize_query(retrieved_by):
                seen.append(pair.retrieved.setdefault((normalize_query(retrieved_by), url), Seen()))
            if cited:
                seen.append(pair.cited_sources.setdefault(url, Seen()))
            if owner == "own":
                seen.append(pair.own.setdefault(url, Seen()))
            for item in seen:
                item.add(run_id)
                item.title, item.snippet, item.owner = item.title or title or "", item.snippet or snippet or "", owner or ""
                if cited:
                    item.cited.add(run_id)
    return pairs


def _needs_of_questions(questions: list[Question]) -> dict[uuid.UUID, tuple[uuid.UUID, str]]:
    """Each Question's Need and how it came to it. A mined Question with no Need of its own
    takes the Need of the Question it was mined from."""
    by_id = {q.id: q for q in questions}
    out: dict[uuid.UUID, tuple[uuid.UUID, str]] = {}
    for question in questions:
        if question.need_id:
            out[question.id] = (question.need_id, question.need_basis or "generated")
            continue
        parent, hops = by_id.get(question.parent_question_id), 0
        while parent is not None and hops < 5:
            if parent.need_id:
                out[question.id] = (parent.need_id, "inherited")
                break
            parent, hops = by_id.get(parent.parent_question_id), hops + 1
    return out


def _similarity(a: str, b: str) -> float:
    value = float(np.dot(np.asarray(embeddings.embed(a), dtype=np.float32), np.asarray(embeddings.embed(b), dtype=np.float32)))
    return round(min(1.0, max(0.0, value)), 4)


def offering_text(offering: Offering) -> str:
    return f"{offering.name}. {offering.summary}".strip()


def _best(pages: dict[str, Seen]) -> tuple[str, Seen] | None:
    """The page seen most: cited runs first, then runs, then the URL, so the choice is stable."""
    if not pages:
        return None
    url = sorted(pages, key=lambda u: (-len(pages[u].cited), -len(pages[u].runs), u))[0]
    return url, pages[url]


def _gap(pair: Pair, elsewhere: dict[str, Seen], offering: Offering) -> dict:
    """Where the project falls out of one engine's answer to one Question, and the page that shows it."""
    found = _best(pair.own)
    if found:                       # the engine had the project's page in hand and cited others
        url, seen = found
        return {"gap": RETRIEVED_NOT_CITED, "page_url": url, "page_title": seen.title, "page_snippet": seen.snippet,
                "evidence_run_id": str(seen.latest), "page_from": "this_engine"}
    found = _best(elsewhere)
    if found:                       # another engine found a page for this Question; this one did not
        url, seen = found
        return {"gap": NOT_RETRIEVED, "page_url": url, "page_title": seen.title, "page_snippet": seen.snippet,
                "evidence_run_id": str(seen.latest), "page_from": "other_engine"}
    listed = [u for u in (offering.page_urls or []) if str(u).strip()]
    if listed:                      # the owner says a page exists; no engine has shown it
        return {"gap": NOT_RETRIEVED, "page_url": str(listed[0]).strip(), "page_title": "", "page_snippet": "",
                "evidence_run_id": None, "page_from": "offering"}
    return {"gap": NO_PAGE, "page_url": None, "page_title": "", "page_snippet": "", "evidence_run_id": None, "page_from": None}


def fingerprint(db: Session, project: Project) -> str:
    """A digest of everything the graph is built from. It changes when a rebuild would."""
    digest = hashlib.sha256()

    def feed(*values) -> None:
        digest.update(repr(values).encode())

    feed(datetime.now(UTC).date().isoformat(), settings.bridge_window_days, project.observe_force_search,
         project.website_url, project.extra_domains)
    feed(db.execute(
        select(func.count(Run.id), func.max(Run.updated_at)).join(Conversation, Conversation.id == Run.conversation_id)
        .where(Conversation.project_id == project.id, Run.mode == "native", Run.status == "completed")
    ).one())
    for row in db.execute(select(Question.id, Question.need_id, Question.status, Question.archived_at.is_(None),
                                 Question.parent_question_id, Question.text)
                          .where(Question.project_id == project.id, Question.status == "accepted").order_by(Question.id)):
        feed(*row)
    for row in db.execute(select(Need.id, Need.text, Need.archived_at.is_(None)).where(Need.project_id == project.id).order_by(Need.id)):
        feed(*row)
    for row in db.execute(select(Offering.id, Offering.name, Offering.summary, Offering.page_urls, Offering.archived_at.is_(None))
                          .where(Offering.project_id == project.id).order_by(Offering.id)):
        feed(*row)
    for row in db.execute(select(NeedOffering.need_id, NeedOffering.offering_id).join(Need, Need.id == NeedOffering.need_id)
                          .where(Need.project_id == project.id).order_by(NeedOffering.need_id, NeedOffering.offering_id)):
        feed(*row)
    feed(db.scalar(select(func.count(Competitor.id)).where(Competitor.project_id == project.id, Competitor.archived_at.is_(None))))
    return digest.hexdigest()


def is_stale(db: Session, project: Project) -> bool:
    return project.bridge_fingerprint != fingerprint(db, project)


def build(db: Session, project: Project) -> dict:
    """Rebuild the project's edges and Pathways from what is stored now."""
    lock_project(db, project.id)
    stamp = fingerprint(db, project)
    rivals = bool(db.scalar(select(func.count(Competitor.id)).where(
        Competitor.project_id == project.id, Competitor.archived_at.is_(None))))
    questions = list(db.scalars(select(Question).where(
        Question.project_id == project.id, Question.status == "accepted", Question.archived_at.is_(None),
    ).order_by(Question.created_at, Question.id)))
    by_question = {q.id: q for q in questions}
    needs = {n.id: n for n in db.scalars(select(Need).where(Need.project_id == project.id, Need.archived_at.is_(None))
                                         .order_by(Need.created_at, Need.id))}
    offerings = {o.id: o for o in db.scalars(select(Offering).where(
        Offering.project_id == project.id, Offering.archived_at.is_(None)).order_by(Offering.created_at, Offering.id))}
    links = [link for link in db.scalars(
        select(NeedOffering).join(Need, Need.id == NeedOffering.need_id).where(Need.project_id == project.id)
        .order_by(NeedOffering.created_at, NeedOffering.id)
    ) if link.need_id in needs and link.offering_id in offerings]
    need_of = {qid: pair for qid, pair in _needs_of_questions(questions).items() if pair[0] in needs}
    pairs = {key: pair for key, pair in _pairs(db, _observed_runs(db, project)).items() if key[0] in by_question}

    db.execute(delete(GraphEdge).where(GraphEdge.project_id == project.id))
    edges: list[GraphEdge] = []

    def edge(kind: str, source: tuple[str, object], target: tuple[str, object], **fields) -> None:
        edges.append(GraphEdge(project_id=project.id, kind=kind, from_kind=source[0], from_key=str(source[1]),
                               to_kind=target[0], to_key=str(target[1]), **fields))

    relevance: dict[tuple[uuid.UUID, uuid.UUID], float] = {}
    for link in links:
        value = _similarity(needs[link.need_id].text, offering_text(offerings[link.offering_id]))
        relevance[(link.need_id, link.offering_id)] = value
        edge("need_offering", ("need", link.need_id), ("offering", link.offering_id), similarity=value, basis=link.origin)
    for question_id, (need_id, basis) in need_of.items():
        edge("need_question", ("need", need_id), ("question", question_id), question_id=question_id, basis=basis)
    for (question_id, target), pair in pairs.items():
        common = {"question_id": question_id, "engine_target": target}
        for query, seen in pair.queries.items():
            edge("question_query", ("question", question_id), ("query", query), runs=len(seen.runs), run_id=seen.latest, **common)
        for (query, url), seen in pair.retrieved.items():
            edge("query_source", ("query", query), ("source", url), runs=len(seen.runs), run_id=seen.latest,
                 detail={"title": seen.title[:300], "owner": seen.owner, "cited_runs": len(seen.cited)}, **common)
        for url, seen in pair.cited_sources.items():
            edge("answer_source", ("question", question_id), ("source", url), runs=len(seen.runs), run_id=seen.latest,
                 detail={"title": seen.title[:300], "owner": seen.owner}, **common)
    db.add_all(edges)

    # Every Question and engine that issued a query or cited a source, to measure reach.
    used_query: dict[str, set] = {}
    used_source: dict[str, set] = {}
    for key, pair in pairs.items():
        for query in pair.queries:
            used_query.setdefault(query, set()).add(key)
        for url in pair.cited_sources:
            used_source.setdefault(url, set()).add(key)

    existing = {(p.need_id, p.offering_id): p for p in db.scalars(select(Pathway).where(Pathway.project_id == project.id))}
    live: set[tuple[uuid.UUID, uuid.UUID]] = set()
    for need_id, need in needs.items():
        own_questions = [q for q in questions if need_of.get(q.id, (None,))[0] == need_id]
        uncited = [(q, target, pair) for q in own_questions for (qid, target), pair in sorted(pairs.items(), key=lambda kv: kv[0][1])
                   if qid == q.id and pair.runs and not pair.cited]
        if not uncited:
            continue
        waiting = sum(1 for q in own_questions if not any(qid == q.id for qid, _ in pairs))
        for link in (item for item in links if item.need_id == need_id):
            offering = offerings[link.offering_id]
            rows: dict[uuid.UUID, dict] = {}
            gaps: Counter = Counter()
            sharing: set = set()
            runs = rival = 0
            for question, target, pair in uncited:
                elsewhere: dict[str, Seen] = {}
                for (qid, other), other_pair in pairs.items():
                    if qid == question.id and other != target:
                        for url, seen in other_pair.own.items():
                            merged = elsewhere.setdefault(url, Seen(title=seen.title, snippet=seen.snippet, owner=seen.owner))
                            merged.latest = merged.latest or seen.latest
                            merged.runs |= seen.runs
                            merged.cited |= seen.cited
                gap = _gap(pair, elsewhere, offering)
                gaps[gap["gap"]] += 1
                runs, rival = runs + pair.runs, rival + pair.rival
                for query in pair.queries:
                    sharing |= used_query[query]
                for url in pair.cited_sources:
                    sharing |= used_source[url]
                sharing.add((question.id, target))
                row = rows.setdefault(question.id, {
                    "id": str(question.id), "text": question.text, "basis": need_of[question.id][1], "engines": [],
                })
                row["engines"].append({
                    "target": target, "runs": pair.runs, "cited_runs": 0, "competitor_runs": pair.rival,
                    "latest_run_id": str(pair.latest), **gap,
                    "queries": sorted(pair.queries, key=lambda q: (-len(pair.queries[q].runs), q))[:SHOWN],
                    "cited_sources": len(pair.cited_sources),
                })
            # The most common gap among its Questions and engines; on a tie, the earliest stage,
            # because a later fix cannot help where the earlier step already fails.
            gap_type = sorted(gaps, key=lambda g: (-gaps[g], GAPS.index(g)))[0]
            page = next((e["page_url"] for row in rows.values() for e in row["engines"]
                         if e["gap"] == gap_type and e["page_url"]), None)
            cited_elsewhere = [
                {"question_id": str(qid), "target": target, "runs": pair.runs, "cited_runs": pair.cited}
                for (qid, target), pair in sorted(pairs.items(), key=lambda kv: kv[0][1]) if str(qid) in {r["id"] for r in rows.values()} and pair.cited
            ]
            openness = round(1 - rival / runs, 4) if rivals and runs else None
            reach = len(sharing)
            value = relevance[(need_id, offering.id)]
            fields = {
                "gap_type": gap_type, "relevance": value, "openness": openness, "reach": reach,
                "score": round(value * (openness if openness is not None else 1.0) * reach, 4), "active": True,
                "detail": {
                    "questions": list(rows.values()), "gaps": dict(gaps), "runs": runs, "page_url": page,
                    "waiting_questions": waiting, "cited_elsewhere": cited_elsewhere, "link": link.origin,
                    "reach_questions": len({qid for qid, _ in sharing}), "reach_targets": sorted({t for _, t in sharing}),
                },
            }
            row = existing.get((need_id, offering.id))
            if row is None:
                row = Pathway(project_id=project.id, need_id=need_id, offering_id=offering.id, status="open", **fields)
                db.add(row)
            else:
                for key, item in fields.items():
                    setattr(row, key, item)
            live.add((need_id, offering.id))
    for key, row in existing.items():
        if key not in live:
            row.active = False
    project.bridge_built_at, project.bridge_fingerprint = datetime.now(UTC), stamp
    db.flush()
    return {"edges": len(edges), "pathways": len(live), "observations": sum(pair.runs for pair in pairs.values())}


def rebuild_stale(limit: int = 1) -> int:
    """Rebuild projects whose stored graph no longer matches their data. Called by an idle worker."""
    with session_scope() as db:
        ids = list(db.scalars(select(Project.id).where(Project.archived_at.is_(None)).order_by(Project.bridge_built_at.nulls_first())))
    done = 0
    for project_id in ids:
        if done >= limit:
            break
        try:
            with session_scope() as db:
                project = db.get(Project, project_id)
                if project is not None and is_stale(db, project):
                    found = build(db, project)
                    done += 1
                    logger.info("bridge rebuilt: %d edge(s), %d pathway(s)", found["edges"], found["pathways"],
                                extra={"project_id": str(project_id)})
        except Exception:
            logger.exception("bridge rebuild failed for project %s", project_id)
    return done
