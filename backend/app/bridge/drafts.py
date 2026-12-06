"""Drafting the rules that test a Pathway, from what was observed. No model is called.

Each gap gets the rule that addresses it, and always a rule at the level of the
search listing, because the simulated engine mostly answers from listings:

- no page: a mock page on the project's own site, and an injection that puts it in
  front of the engine for each of the Pathway's Questions. The page text is an
  outline a person must fill in.
- a page exists but is not retrieved: an injection of that page for each Question,
  with the title and snippet a live engine was shown where one was observed.
- a page is retrieved but not cited: a listing override that says what the page
  answers, and a page patch asking for a direct answer with nothing new added.
"""
from __future__ import annotations

import re
import uuid

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.bridge.graph import NO_PAGE, NOT_RETRIEVED, RETRIEVED_NOT_CITED
from backend.app.measure.identity import host_of
from backend.app.models import (
    ListingOverride,
    MockPage,
    Need,
    Offering,
    PagePatch,
    Project,
    QueryInjection,
)
from backend.app.services import embeddings

SNIPPET = 300
PATCH_PROMPT = (
    "Near the top of the page, add a short section that answers these questions directly:\n{questions}\n"
    "Use only what the page already says. Keep every existing fact, number and link unchanged, "
    "and add no fact, number or link that is not already on the page."
)


def _short(text: str, limit: int = SNIPPET) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


_SLUG_WORDS = 8
# Words an address should not end on when it is cut short.
_DANGLING = frozenset(
    "a about across after against along among an and around as at before behind between but by during for from "
    "in into my nor of off on onto or our over per so than that the their through to toward towards under until "
    "upon via while with within without your".split()
)


def _slug(text: str) -> str:
    words = re.findall(r"[a-z0-9]+", text.lower())
    kept = words[:_SLUG_WORDS]
    while len(kept) > 1 and len(words) > len(kept) and kept[-1] in _DANGLING:
        kept.pop()
    return "-".join(kept) or "answer"


def _page_title(need: Need) -> str:
    """The page answers every Question of the need, so it is titled by the need, not by one of the Questions."""
    return " ".join(need.text.split()).rstrip(".") or "Answer"


def _page(detail: dict, gap: str) -> dict | None:
    """The page this gap is about: one an engine showed for this gap, else any page the Pathway knows."""
    engines = [e for q in detail.get("questions", []) for e in q["engines"] if e.get("page_url")]
    return next((e for e in engines if e["gap"] == gap), None) or (engines[0] if engines else None)


def draft(db: Session, world_id: uuid.UUID, project: Project, need: Need, offering: Offering, detail: dict, gap: str) -> list[dict]:
    """Add the rules for `gap` to the world and return what was added."""
    questions = [q["text"] for q in detail.get("questions", [])]
    page = _page(detail, gap)
    rules: list[dict] = []

    def inject(url: str, title: str, snippet: str, listing: str) -> None:
        for text in questions:
            row = QueryInjection(world_id=world_id, topic=text, topic_embedding=embeddings.embed(text), url=url,
                                 title=title, snippet=snippet, position=1)
            db.add(row)
            db.flush()
            rules.append({"type": "injection", "id": str(row.id), "url": url, "topic": text, "title": title,
                          "snippet": snippet, "listing": listing})

    if gap == NO_PAGE:
        host = host_of(project.website_url) or "example.com"
        url = f"https://{host}/answers/{_slug(need.text)}"
        title = _page_title(need)
        content = "\n".join([
            f"# {title}", "", "[Outline. Write the answer here before reading much into a result.]", "",
            *(f"## {text}" for text in questions), "", f"{offering.name}: {offering.summary}".strip(),
        ])
        existing = db.scalar(select(MockPage).where(MockPage.world_id == world_id, MockPage.url == url, MockPage.retired_at.is_(None)))
        if existing is None:
            row = MockPage(world_id=world_id, url=url, title=_short(title, 200), content=content)
            db.add(row)
            db.flush()
            rules.append({"type": "mock_page", "id": str(row.id), "url": url, "title": row.title, "outline": True})
        inject(url, _short(title, 200), _short(offering.summary or offering.name), "offering")
    elif gap == NOT_RETRIEVED:
        if page is None:
            raise HTTPException(422, "page_required")
        observed = bool(page.get("page_title") or page.get("page_snippet"))
        inject(page["page_url"], _short(page.get("page_title") or offering.name, 200),
               _short(page.get("page_snippet") or offering.summary or offering.name), "observed" if observed else "offering")
    elif gap == RETRIEVED_NOT_CITED:
        if page is None:
            raise HTTPException(422, "page_required")
        url = page["page_url"]
        title = _short(page.get("page_title") or offering.name, 200)
        snippet = _short(f"Answers \"{questions[0]}\" directly. {page.get('page_snippet') or ''}" if questions else page.get("page_snippet") or "")
        old = db.scalar(select(ListingOverride).where(ListingOverride.world_id == world_id, ListingOverride.url == url,
                                                      ListingOverride.retired_at.is_(None)))
        if old is not None:
            old.retired_at = _now()
            db.flush()
        row = ListingOverride(world_id=world_id, url=url, title=title, snippet=snippet, replaces_id=old.id if old else None)
        db.add(row)
        db.flush()
        rules.append({"type": "listing_override", "id": str(row.id), "url": url, "title": title, "snippet": snippet})
        old = db.scalar(select(PagePatch).where(PagePatch.world_id == world_id, PagePatch.url == url, PagePatch.retired_at.is_(None)))
        if old is not None:
            old.retired_at = _now()
            db.flush()
        prompt = PATCH_PROMPT.format(questions="\n".join(f"- {text}" for text in questions))
        patch = PagePatch(world_id=world_id, url=url, prompt=prompt, replaces_id=old.id if old else None)
        db.add(patch)
        db.flush()
        rules.append({"type": "page_patch", "id": str(patch.id), "url": url, "prompt": prompt})
    else:
        raise HTTPException(422, "unknown_gap_type")
    return rules


def _now():
    from datetime import UTC, datetime

    return datetime.now(UTC)
