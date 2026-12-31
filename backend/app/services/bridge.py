"""Bridge as the API sees it: Pathways, the evidence behind one, Needs, and opening one in Simulate."""
from __future__ import annotations

import uuid

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.adapters import engine as engines
from backend.app.bridge import drafts, graph, rewrite
from backend.app.config import settings
from backend.app.discover import generate
from backend.app.discover.searches import offered
from backend.app.measure.identity import host_of
from backend.app.models import (
    Competitor,
    Experiment,
    GraphEdge,
    Job,
    Need,
    NeedOffering,
    Offering,
    Pathway,
    Project,
    Question,
    Run,
)
from backend.app.services import needs as needs_service
from backend.app.services import observe, sites, worlds
from backend.app.services.observe import _default_world
from backend.app.services.ownership import owned_project, owned_question

STATUSES = ("open", "dismissed")
MENTION = "mention"     # a test that is not one of the three gaps: a mention on a page the engines cite
OTHER_PAGES = 50        # third-party pages listed on a Pathway's page
LISTED = 100
SHOWN_ANSWERS = 5      # answers linked per Question and engine on a Pathway's page


def owned_pathway(db: Session, pathway_id: uuid.UUID, user) -> Pathway:
    row = db.get(Pathway, pathway_id)
    if row is None:
        raise HTTPException(404, "not_found")
    owned_project(db, row.project_id, user)
    return row


def _row(pathway: Pathway, need: Need, offering: Offering, experiments: int = 0) -> dict:
    detail = pathway.detail or {}
    # The stored reach counts the Pathway's own Questions, once per engine, and the others that share
    # its searches or sources. The score is sorted on that total; what a person is shown is the others.
    own = sum(len(q["engines"]) for q in detail.get("questions", []))
    return {
        "id": str(pathway.id), "status": pathway.status, "active": pathway.active,
        "need": {"id": str(need.id), "text": need.text}, "offering": {"id": str(offering.id), "name": offering.name},
        "gap_type": pathway.gap_type, "relevance": pathway.relevance, "openness": pathway.openness,
        "reach": max(0, pathway.reach - own), "score": pathway.score,
        "questions": len(detail.get("questions", [])), "runs": detail.get("runs", 0),
        "targets": sorted({e["target"] for q in detail.get("questions", []) for e in q["engines"]}),
        "page_url": detail.get("page_url"), "experiments": experiments, "updated_at": pathway.updated_at,
    }


def _other_pages(db: Session, project_id: uuid.UUID, details: dict[uuid.UUID, dict]) -> dict[uuid.UUID, list[dict]]:
    """Per Pathway, the third-party pages engines cited where they did not cite the project.

    A mention on one of them is another way into the same answers. Each page carries whether a
    mention could be had there, and the list is sorted with the reachable ones first. It is read
    when asked for, not stored: a label a person corrects shows at once.
    """
    wanted: dict[tuple[str, str], list[uuid.UUID]] = {}
    for pathway_id, detail in details.items():
        for question in detail.get("questions", []):
            for engine in question["engines"]:
                wanted.setdefault((question["id"], engine["target"]), []).append(pathway_id)
    out: dict[uuid.UUID, dict[str, dict]] = {pathway_id: {} for pathway_id in details}
    if not wanted:
        return {pathway_id: [] for pathway_id in details}
    reach = sites.reader(db, project_id)
    for edge in db.scalars(select(GraphEdge).where(
        GraphEdge.project_id == project_id, GraphEdge.kind == "answer_source",
        GraphEdge.question_id.in_({uuid.UUID(question_id) for question_id, _ in wanted}),
    )):
        owner = (edge.detail or {}).get("owner") or "third_party"
        if owner in ("own", "competitor"):
            continue
        host = host_of(edge.to_key)
        label = reach(host, owner)
        for pathway_id in wanted.get((str(edge.question_id), edge.engine_target or ""), []):
            page = out[pathway_id].setdefault(edge.to_key, {
                "url": edge.to_key, "title": (edge.detail or {}).get("title") or "", "host": host,
                "reach": label["reach"] if label else None, "runs": 0, "question_ids": set(),
            })
            page["runs"] += edge.runs
            page["question_ids"].add(str(edge.question_id))
    order = {sites.ASK: 0, sites.POST: 0, None: 1, sites.NO: 2, sites.RIVAL: 2}
    return {
        pathway_id: [
            {**page, "question_ids": sorted(page["question_ids"])}
            for page in sorted(pages.values(), key=lambda p: (order.get(p["reach"], 1), -len(p["question_ids"]), -p["runs"], p["url"]))
        ]
        for pathway_id, pages in out.items()
    }


def _reachable_sites(pages: list[dict]) -> int:
    return len({page["host"] for page in pages if page["reach"] in (sites.POST, sites.ASK)})


def overview(db: Session, user, project_id: uuid.UUID) -> dict:
    project = owned_project(db, project_id, user)
    rows = db.execute(
        select(Pathway, Need, Offering).join(Need, Need.id == Pathway.need_id).join(Offering, Offering.id == Pathway.offering_id)
        .where(Pathway.project_id == project.id, Pathway.active).order_by(Pathway.score.desc(), Pathway.created_at, Pathway.id)
    ).all()
    tested = dict(db.execute(
        select(Experiment.pathway_id, func.count(Experiment.id)).where(Experiment.project_id == project.id, Experiment.pathway_id.is_not(None))
        .group_by(Experiment.pathway_id)
    ).all())
    questions = list(db.scalars(select(Question).where(
        Question.project_id == project.id, Question.status == "accepted", Question.archived_at.is_(None),
    ).order_by(Question.created_at, Question.id)))
    # Accepted Questions no Pathway can rest on, each with the Need a model proposed for it
    # (not yet accepted) and the Needs nearest to it in meaning, for the list to open with.
    loose = needs_service.without_need(db, project.id)
    live = needs_service.live_needs(db, project.id)
    by_id = {need.id: need for need in live}
    unassigned = []
    # The ones a person said express no Need come last: they are settled, and can still be changed.
    for q in sorted(loose, key=lambda q: q.need_basis == needs_service.NONE)[:LISTED]:
        proposed = by_id.get(q.suggested_need_id)
        unassigned.append({
            "id": str(q.id), "text": q.text,
            "suggested_need": {"id": str(proposed.id), "text": proposed.text} if proposed else None,
            "no_fit": q.need_basis == needs_service.NO_FIT, "no_need": q.need_basis == needs_service.NONE,
            "closest": needs_service.closest(live, list(q.embedding) if q.embedding is not None else None, q.text),
        })
    others = _other_pages(db, project.id, {p.id: p.detail or {} for p, _, _ in rows})
    return {
        "pathways": [{**_row(p, n, o, tested.get(p.id, 0)), "other_sites": _reachable_sites(others[p.id])} for p, n, o in rows],
        "built_at": project.bridge_built_at, "stale": graph.is_stale(db, project), "window_days": settings.bridge_window_days,
        "has_competitors": bool(db.scalar(select(func.count(Competitor.id)).where(
            Competitor.project_id == project.id, Competitor.archived_at.is_(None)))),
        "accepted_questions": len(questions),
        "unassigned_questions": unassigned,
        # Accepted Questions a person said express no Need: in no Pathway, and not asked about again.
        "no_need_questions": sum(1 for q in loose if q.need_basis == needs_service.NONE),
        "need_suggestions": needs_service.status(db, project.id),
        "needs": list_needs(db, user, project_id),
    }


def rebuild(db: Session, user, project_id: uuid.UUID) -> dict:
    project = owned_project(db, project_id, user)
    return graph.build(db, project)


def _answers(db: Session, project: Project, detail: dict) -> list[dict]:
    """The answers a Pathway rests on, per Question and engine, newest first.

    They are the same Observations the graph was built from: completed, inside the window and made
    under the project's search setting. Each carries the number the Question's page gives it, so
    "Answer 3" is the same answer on both pages. They are read here, not stored with the Pathway.
    """
    pairs = {(q["id"], e["target"]) for q in detail.get("questions", []) for e in q["engines"]}
    if not pairs:
        return []
    by_pair: dict[tuple[str, str], list[Run]] = {}
    for run in db.scalars(select(Run).where(
        Run.mode == "native", Run.question_id.in_({uuid.UUID(question_id) for question_id, _ in pairs}),
    ).order_by(Run.created_at.desc(), Run.id)):
        by_pair.setdefault((str(run.question_id), run.engine_target or ""), []).append(run)
    since = graph.window_start()
    out = []
    for question in detail.get("questions", []):
        for engine in question["engines"]:
            listed = observe.in_mode(by_pair.get((question["id"], engine["target"]), []), project)[0][:observe.LISTED_RUNS]
            answers = [
                {"conversation_id": str(run.conversation_id), "number": len(listed) - index, "created_at": run.created_at,
                 "mentioned": bool(run.metrics.get("mentioned")), "not_found": bool(run.metrics.get("not_found"))}
                for index, run in enumerate(listed)
                if run.status == "completed" and run.metrics and run.created_at >= since
            ]
            out.append({"question_id": question["id"], "target": engine["target"], "total": len(answers),
                        "answers": answers[:SHOWN_ANSWERS]})
    return out


def get_pathway(db: Session, user, pathway_id: uuid.UUID) -> dict:
    pathway = owned_pathway(db, pathway_id, user)
    need, offering = db.get(Need, pathway.need_id), db.get(Offering, pathway.offering_id)
    question_ids = [uuid.UUID(q["id"]) for q in (pathway.detail or {}).get("questions", [])]
    uncited = {(q["id"], e["target"]) for q in (pathway.detail or {}).get("questions", []) for e in q["engines"]}
    reach = sites.reader(db, pathway.project_id)
    edges = []
    if question_ids:
        for row in db.scalars(select(GraphEdge).where(
            GraphEdge.project_id == pathway.project_id, GraphEdge.question_id.in_(question_ids),
            GraphEdge.kind.in_(("question_query", "query_source", "answer_source")),
        ).order_by(GraphEdge.kind, GraphEdge.runs.desc(), GraphEdge.to_key)):
            if (str(row.question_id), row.engine_target) in uncited:
                edges.append({
                    "kind": row.kind, "question_id": str(row.question_id), "target": row.engine_target,
                    "from": row.from_key, "to": row.to_key, "runs": row.runs, "run_id": str(row.run_id) if row.run_id else None,
                    "simulated": row.simulated, **(row.detail or {}),
                })
                if row.kind == "answer_source":
                    # Whether a mention could be had on the site, read now so that a corrected label shows at once.
                    edges[-1]["reach"] = (reach(host_of(row.to_key), (row.detail or {}).get("owner") or "third_party") or {}).get("reach")
    experiments = [
        {"id": str(e.id), "name": e.name, "status": e.status, "verdict": e.verdict}
        for e in db.scalars(select(Experiment).where(Experiment.pathway_id == pathway.id).order_by(Experiment.created_at.desc()))
    ]
    others = _other_pages(db, pathway.project_id, {pathway.id: pathway.detail or {}})[pathway.id]
    return {
        **_row(pathway, need, offering, len(experiments)), "detail": pathway.detail or {}, "edges": edges,
        "other_sites": _reachable_sites(others), "other_pages": others[:OTHER_PAGES], "other_pages_total": len(others),
        "answers": _answers(db, db.get(Project, pathway.project_id), pathway.detail or {}),
        "offering_summary": offering.summary, "offering_pages": list(offering.page_urls or []),
        "experiment_list": experiments, "world_ids": list(pathway.world_ids or []),
        "rewrites": [_rewrite(job) for job in _rewrites(db, pathway.id)],
        "rewrite_model": generate.model(), "model_configured": engines.configured(),
    }


def _rewrites(db: Session, pathway_id: uuid.UUID, *, active_only: bool = False) -> list[Job]:
    query = select(Job).where(Job.kind == rewrite.KIND, Job.payload["pathway_id"].astext == str(pathway_id))
    if active_only:
        query = query.where(Job.status.in_(("queued", "running")))
    return list(db.scalars(query.order_by(Job.created_at.desc(), Job.id).limit(5)))


def _rewrite(job: Job) -> dict:
    return {"id": str(job.id), "status": job.status, "error": job.error, "world_id": (job.payload or {}).get("world_id"),
            "url": (job.payload or {}).get("url"), "result": job.result, "created_at": job.created_at}


def start_rewrite(db: Session, user, pathway_id: uuid.UUID, world_id: uuid.UUID) -> dict:
    """Queue one model call that rewrites the Pathway's page for a world opened from it."""
    pathway = owned_pathway(db, pathway_id, user)
    if str(world_id) not in (pathway.world_ids or []):
        raise HTTPException(422, "world_not_from_pathway")
    world = worlds.get_world(db, user, world_id)
    if world.archived_at is not None:
        raise HTTPException(422, "world_not_from_pathway")
    detail = pathway.detail or {}
    page = detail.get("page_url") or next(
        (e["page_url"] for q in detail.get("questions", []) for e in q["engines"] if e.get("page_url")), None)
    if not page:
        raise HTTPException(422, "page_required")
    if not engines.configured():
        raise HTTPException(409, "model_not_configured")
    if _rewrites(db, pathway.id, active_only=True):
        raise HTTPException(409, "rewrite_running")
    job = Job(kind=rewrite.KIND, status="queued", owner_id=user.id, project_id=pathway.project_id, payload={
        "pathway_id": str(pathway.id), "world_id": str(world_id), "url": page,
        "questions": [q["text"] for q in detail.get("questions", [])],
    })
    db.add(job)
    db.flush()
    return _rewrite(job)


def set_status(db: Session, user, pathway_id: uuid.UUID, status: str) -> dict:
    pathway = owned_pathway(db, pathway_id, user)
    if status not in STATUSES:
        raise HTTPException(422, "unknown_status")
    pathway.status = status
    db.flush()
    return get_pathway(db, user, pathway_id)


def simulate(db: Session, user, pathway_id: uuid.UUID, intervention: str | None, url: str | None = None) -> dict:
    """Open a Pathway in Simulate: a copy of the project's default world with the rule that tests its gap.

    A mention on a page the engines cite is the one test nothing is drafted for: what the page
    would say about the project is the person's to write. The new world is left empty and the
    answer names the page, so that the experiment page can open the form for it.
    """
    pathway = owned_pathway(db, pathway_id, user)
    if not pathway.active:
        raise HTTPException(409, "pathway_not_current")
    gap = intervention or pathway.gap_type
    if gap not in (*graph.GAPS, MENTION):
        raise HTTPException(422, "unknown_gap_type")
    project = db.get(Project, pathway.project_id)
    need, offering = db.get(Need, pathway.need_id), db.get(Offering, pathway.offering_id)
    page = None
    if gap == MENTION:
        pages = _other_pages(db, project.id, {pathway.id: pathway.detail or {}})[pathway.id]
        page = next((p for p in pages if p["url"] == url), None)
        if page is None:
            raise HTTPException(422, "page_required")
    baseline = _default_world(db, project.id)
    world = worlds.copy_world(db, user, baseline.id, f"Pathway: {need.text}"[:200])
    rules = [] if page else drafts.draft(db, world.id, project, need, offering, pathway.detail or {}, gap)
    pathway.world_ids = [*(pathway.world_ids or []), str(world.id)]
    db.flush()
    questions = (pathway.detail or {}).get("questions", [])
    return {
        "pathway_id": str(pathway.id), "gap_type": gap, "world_id": str(world.id), "world_name": world.name,
        "baseline_world_id": str(baseline.id), "question_ids": [q["id"] for q in questions], "rules": rules,
        "name": f"{need.text}"[:200],
        # The page to get a mention on, with the Questions it was cited for.
        "goal": {"url": page["url"], "title": page["title"], "question_ids": page["question_ids"]} if page else None,
    }


# ── Needs ─────────────────────────────────────────────────────────────────────

def list_needs(db: Session, user, project_id: uuid.UUID) -> list[dict]:
    owned_project(db, project_id, user)
    needs = list(db.scalars(select(Need).where(Need.project_id == project_id, Need.archived_at.is_(None))
                            .order_by(Need.created_at, Need.id)))
    links: dict[uuid.UUID, list[dict]] = {}
    for link, offering in db.execute(
        select(NeedOffering, Offering).join(Offering, Offering.id == NeedOffering.offering_id).join(Need, Need.id == NeedOffering.need_id)
        .where(Need.project_id == project_id, Offering.archived_at.is_(None)).order_by(NeedOffering.created_at, NeedOffering.id)
    ):
        links.setdefault(link.need_id, []).append({"id": str(offering.id), "name": offering.name, "origin": link.origin})
    counts: dict[tuple[uuid.UUID, str], int] = {(need_id, status): n for need_id, status, n in db.execute(
        select(Question.need_id, Question.status, func.count(Question.id)).where(
            Question.project_id == project_id, Question.status.in_(["accepted", "candidate"]), Question.archived_at.is_(None),
            Question.need_id.is_not(None), offered(),
        ).group_by(Question.need_id, Question.status)
    )}
    # "questions" are the accepted ones, which is what a Pathway can rest on; "candidates" still wait for review.
    return [{"id": str(n.id), "text": n.text, "origin": n.origin, "offerings": links.get(n.id, []),
             "questions": counts.get((n.id, "accepted"), 0), "candidates": counts.get((n.id, "candidate"), 0)} for n in needs]


def create_need(db: Session, user, project_id: uuid.UUID, text: str, offering_id: uuid.UUID) -> dict:
    owned_project(db, project_id, user)
    text = " ".join(text.split())[:500]
    if not text:
        raise HTTPException(422, "need_text_required")
    offering = db.get(Offering, offering_id)
    if offering is None or offering.project_id != project_id or offering.archived_at is not None:
        raise HTTPException(422, "offering_not_in_project")
    need = db.scalar(select(Need).where(Need.project_id == project_id, Need.archived_at.is_(None), func.lower(Need.text) == text.lower()))
    if need is None:
        need = Need(project_id=project_id, offering_id=offering.id, text=text, origin="manual")
        db.add(need)
        db.flush()
    link_offering(db, need.id, offering.id, "manual")
    return next(row for row in list_needs(db, user, project_id) if row["id"] == str(need.id))


def link_offering(db: Session, need_id: uuid.UUID, offering_id: uuid.UUID, origin: str) -> None:
    """Record that an Offering could answer a Need. Harmless when the link is already there."""
    if db.scalar(select(NeedOffering.id).where(NeedOffering.need_id == need_id, NeedOffering.offering_id == offering_id)) is None:
        db.add(NeedOffering(need_id=need_id, offering_id=offering_id, origin=origin))
        db.flush()


def assign_need(db: Session, user, question_id: uuid.UUID, need_id: uuid.UUID | None) -> Question:
    """A person says which Need a Question expresses, or that it expresses none. Either way
    a Need a model proposed for it is dropped: the person has decided."""
    question = owned_question(db, question_id, user)
    question.suggested_need_id = None
    if need_id is None:
        question.need_id, question.need_basis = None, needs_service.NONE
    else:
        need = db.get(Need, need_id)
        if need is None or need.project_id != question.project_id or need.archived_at is not None:
            raise HTTPException(422, "need_not_in_project")
        question.need_id, question.need_basis = need.id, "assigned"
    db.flush()
    return question
