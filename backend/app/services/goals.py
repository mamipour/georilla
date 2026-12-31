"""A goal: everything a change does to one page, read, saved and removed as one thing.

A change is made of four kinds of rule. A person thinks in pages: "improve this page of
mine", "get mentioned on that page", "publish a new page". A goal is the set of live rules
of one world that share a page address. Nothing is stored about a goal itself: it is read
off the rules, so rules drafted from a Pathway or added one at a time are goals too, and a
copy of a world carries its goals with it.

How a goal becomes rules:

- a new page: a mock page, and one injection per Question that puts it in the results;
- a page that is in the results today, reworded: one injection per Question that lists it
  as it reads today and is shown on both sides of an Experiment, and a listing override
  with the new wording, which only the changed side has;
- a page that is not in the results today: one injection per Question with the new
  wording, on the changed side only, because being found is part of what is tested;
- a page the test's own search already returns: the listing override alone;
- a change to the page's text: a page patch, which matters only when the engine opens it.
"""
from __future__ import annotations

import uuid

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.measure.identity import host_of, is_project_url, normalize_query, normalize_url
from backend.app.models import (
    Experiment,
    ExperimentSearchPin,
    ListingOverride,
    MockPage,
    PagePatch,
    Project,
    QueryInjection,
    Question,
    Run,
    SourceObservation,
)
from backend.app.services import embeddings, observe
from backend.app.services.ownership import owned_project, owned_world

SNIPPET = 300
_KINDS = (QueryInjection, ListingOverride, PagePatch, MockPage)


def _short(text: str, limit: int = SNIPPET) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def _live(db: Session, model, world_id: uuid.UUID) -> list:
    return list(db.scalars(
        select(model).where(model.world_id == world_id, model.retired_at.is_(None)).order_by(model.created_at, model.id)
    ))


def _retire(db: Session, world_id: uuid.UUID, key: str) -> int:
    from backend.app.services.worlds import _retire as retire

    gone = 0
    for model in _KINDS:
        for rule in _live(db, model, world_id):
            if normalize_url(rule.url) == key:
                retire(db, rule)
                gone += 1
    return gone


def list_goals(db: Session, user, world_id: uuid.UUID) -> list[dict]:
    """The world's live rules, grouped by the page they touch, in the order the pages were first touched."""
    world = owned_world(db, world_id, user)
    project = db.get(Project, world.project_id)
    domains = [project.website_url, *(project.extra_domains or [])]
    goals: dict[str, dict] = {}

    def goal(url: str) -> dict:
        return goals.setdefault(normalize_url(url), {
            "url": url, "host": host_of(url), "kind": "own" if is_project_url(url, domains) else "other",
            "listing": None, "today": None, "in_results": False, "both_sides": False, "question_ids": [],
            "topics": [], "position": 1, "page_prompt": "", "new_page": None,
            "rules": {"injections": [], "override": None, "page_patch": None, "mock_page": None},
        })

    for rule in _live(db, MockPage, world_id):
        found = goal(rule.url)
        found["kind"], found["new_page"] = "new", {"title": rule.title, "content": rule.content}
        found["rules"]["mock_page"] = str(rule.id)
    for rule in _live(db, QueryInjection, world_id):
        found = goal(rule.url)
        if not found["in_results"]:
            found["position"] = rule.position
            listing = {"title": rule.title, "snippet": rule.snippet}
            if rule.on_both_sides:
                found["today"] = listing
            else:
                found["listing"] = listing
        found["in_results"] = True
        found["both_sides"] = found["both_sides"] or rule.on_both_sides
        if rule.question_id is not None:
            found["question_ids"].append(str(rule.question_id))
        else:
            found["topics"].append(rule.topic)
        found["rules"]["injections"].append(str(rule.id))
    for rule in _live(db, ListingOverride, world_id):
        found = goal(rule.url)
        found["listing"] = {"title": rule.title, "snippet": rule.snippet}     # the override is what the changed side reads
        found["rules"]["override"] = str(rule.id)
    for rule in _live(db, PagePatch, world_id):
        found = goal(rule.url)
        found["page_prompt"] = rule.prompt
        found["rules"]["page_patch"] = str(rule.id)
    # Rules saved together share a timestamp, so the Questions are put in the order of the Question list.
    order = {str(question_id): index for index, question_id in enumerate(db.scalars(
        select(Question.id).where(Question.project_id == world.project_id).order_by(Question.created_at, Question.id)))}
    for found in goals.values():
        found["question_ids"].sort(key=lambda question_id: order.get(question_id, len(order)))
    return list(goals.values())


def save_goal(db: Session, user, world_id: uuid.UUID, fields: dict) -> dict:
    """Replace everything the world does to one page with what `fields` describes."""
    world = owned_world(db, world_id, user)
    if world.is_default or world.archived_at is not None:
        raise HTTPException(409, "world_not_editable")
    url = str(fields.get("url") or "").strip()
    if not host_of(url) or not url.lower().startswith(("http://", "https://")):
        raise HTTPException(422, "url_required")
    listing = fields.get("listing") or {}
    title, snippet = " ".join(str(listing.get("title") or "").split())[:500], str(listing.get("snippet") or "").strip()[:2000]
    today = fields.get("today") or {}
    today_title, today_snippet = " ".join(str(today.get("title") or "").split())[:500], str(today.get("snippet") or "").strip()[:2000]
    new_page = fields.get("new_page")
    in_results, both_sides = bool(fields.get("in_results")), bool(fields.get("both_sides")) and not new_page
    prompt = str(fields.get("page_prompt") or "").strip()
    position = 1 if fields.get("position") is None else max(0, min(50, int(fields["position"])))

    questions: list[Question] = []
    for question_id in dict.fromkeys(fields.get("question_ids") or []):
        question = db.get(Question, question_id)
        if question is None or question.project_id != world.project_id:
            raise HTTPException(422, "question_not_in_project")
        questions.append(question)
    if in_results and not questions:
        raise HTTPException(422, "questions_required")
    if new_page is not None and not str(new_page.get("content") or "").strip():
        raise HTTPException(422, "page_text_required")
    if new_page is None and not in_results and not (title or snippet or prompt):
        raise HTTPException(422, "nothing_changed")

    _retire(db, world_id, normalize_url(url))
    if new_page is not None:
        db.add(MockPage(world_id=world_id, url=url, title=" ".join(str(new_page.get("title") or "").split())[:500],
                        content=str(new_page["content"])))
    if in_results:
        # On both sides the injection says how the page reads today, and the override below rewords it.
        shown_title, shown_snippet = (today_title or title, today_snippet) if both_sides else (title or today_title, snippet or today_snippet)
        for question in questions:
            db.add(QueryInjection(
                world_id=world_id, topic=question.text, topic_embedding=embeddings.embed(question.text), url=url,
                title=shown_title, snippet=shown_snippet, position=position, question_id=question.id, on_both_sides=both_sides,
            ))
    if new_page is None and (both_sides or not in_results) and (title or snippet):
        db.add(ListingOverride(world_id=world_id, url=url, title=title, snippet=snippet))
    if new_page is None and prompt:
        db.add(PagePatch(world_id=world_id, url=url, prompt=prompt))
    db.flush()
    key = normalize_url(url)
    return next(goal for goal in list_goals(db, user, world_id) if normalize_url(goal["url"]) == key)


def remove_goal(db: Session, user, world_id: uuid.UUID, url: str) -> int:
    world = owned_world(db, world_id, user)
    if world.is_default:
        raise HTTPException(409, "world_not_editable")
    gone = _retire(db, world_id, normalize_url(url))
    if not gone:
        raise HTTPException(404, "not_found")
    return gone


def _simulated_listing(db: Session, project_id: uuid.UUID, key: str) -> dict | None:
    from backend.app.services.overview import _simulated_listings

    return _simulated_listings(db, project_id).get(key)


def _live_title(db: Session, project_id: uuid.UUID, key: str) -> str:
    """The latest title a real engine gave the page."""
    runs = {r.id: r for r in observe.native_runs(db, project_id=project_id) if r.status == "completed"}
    if not runs:
        return ""
    best, when = "", None
    for run_id, url, title in db.execute(
        select(SourceObservation.run_id, SourceObservation.url, SourceObservation.title)
        .where(SourceObservation.run_id.in_(list(runs)), SourceObservation.title != "")
    ):
        if normalize_url(url) == key and (when is None or runs[run_id].created_at > when):
            best, when = title, runs[run_id].created_at
    return best


def _opening(text: str) -> str:
    """The first lines of a page's own text, without its headings: what a search listing mostly shows."""
    lines = [line for line in (text or "").splitlines() if line.strip() and not line.lstrip().startswith("#")]
    return _short(" ".join(lines))


def _found_for(db: Session, project_id: uuid.UUID, key: str, question_ids: list[uuid.UUID]) -> set[str]:
    """Of these Questions, the ones whose simulated searches returned the page.

    Read from the raw results each Experiment pinned for the searches its runs made, before any
    rule: a page a change put in the results does not count as found.
    """
    searches = db.execute(
        select(Run.question_id, Run.experiment_id, SourceObservation.retrieved_by)
        .join(SourceObservation, SourceObservation.run_id == Run.id)
        .join(Experiment, Experiment.id == Run.experiment_id)
        .where(Experiment.project_id == project_id, Run.question_id.in_(question_ids), SourceObservation.retrieved_by.is_not(None))
        .distinct()
    ).all()
    if not searches:
        return set()
    pins = {
        (experiment_id, query): results for experiment_id, query, results in db.execute(
            select(ExperimentSearchPin.experiment_id, ExperimentSearchPin.query, ExperimentSearchPin.results)
            .where(ExperimentSearchPin.experiment_id.in_({experiment_id for _, experiment_id, _ in searches}))
        )
    }
    return {
        str(question_id) for question_id, experiment_id, query in searches
        if any(normalize_url(r.get("url") or "") == key for r in pins.get((experiment_id, normalize_query(query))) or [])
    }


def listing_today(db: Session, user, project_id: uuid.UUID, url: str, question_ids: list[uuid.UUID] | None = None) -> dict:
    """How a page is listed in search results today, for the "now" side of a rewording.

    The listing is the one the simulated engine's own search gave the page, when it has: with
    OpenAI's search that is the title and snippet the search itself wrote. Otherwise it is the
    page's title and the first lines of its text, read from the page itself. Nothing is written
    and no model is called.

    `in_test_search` says whether a change to the listing alone would be seen. With Questions
    given, it is true only when the simulated search returned the page for every one of them:
    a page found for another Question, or for none yet, has to be put in the results. With no
    Questions it is true when any simulated search of the project returned the page.
    """
    owned_project(db, project_id, user)
    url = str(url or "").strip()
    if not host_of(url) or not url.lower().startswith(("http://", "https://")):
        raise HTTPException(422, "url_required")
    key = normalize_url(url)
    found = _simulated_listing(db, project_id, key)
    asked = list(dict.fromkeys(question_ids or []))
    found_for = len(_found_for(db, project_id, key, asked)) if asked and found else 0
    scope = {"in_test_search": found_for == len(asked) if asked else bool(found),
             "found_for": found_for if asked else None, "asked": len(asked)}
    if found and found.get("snippet"):
        return {"url": url, "title": found.get("title") or "", "snippet": _short(found["snippet"]),
                "source": "search", "seen_at": found.get("seen_at"), "error": None, **scope}
    from backend.app.bridge.rewrite import read_page

    title, text, reason = read_page(url)
    title = (found or {}).get("title") or _live_title(db, project_id, key) or title
    snippet = _opening(text)
    return {"url": url, "title": title, "snippet": snippet, "source": "page" if snippet else "none", "seen_at": None,
            "error": reason, **scope}
