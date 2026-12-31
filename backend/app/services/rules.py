"""Applying a world's search rules to one list of results.

Order, as the models document it: start from the raw results, insert every
QueryInjection whose topic is similar enough to the query, then rewrite the
listing of every row a ListingOverride names. The function is pure, so the
order and the positions can be tested without a database or a model.
"""
from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from backend.app.measure.identity import normalize_url


@dataclass
class Effect:
    kind: str                   # query_injection | listing_override | page_patch | mock_page
    rule_id: Any
    url: str
    query: str = ""
    similarity: float | None = None
    position: int | None = None


def _dot(a: Sequence[float], b: Sequence[float]) -> float:
    return float(sum(x * y for x, y in zip(a, b, strict=False)))


def apply_search_rules(
    query: str,
    raw: list[dict],
    injections: list,
    overrides: list,
    *,
    embed: Callable[[str], Sequence[float]],
    threshold: float,
    limit: int,
    question_id: Any = None,
) -> tuple[list[dict], list[Effect], bool]:
    """Return (delivered rows, effects for the rows delivered, whether anything changed).

    An injection made for the Question being answered (`question_id`) is inserted whatever the
    query: it stands for a page that is in the results for that Question. Every other injection
    is inserted when its topic is similar enough to the query.
    """
    # `published` is the page's age as the search stated it. It stays with the page when its
    # listing is reworded; a page put into the results has none.
    rows: list[dict] = [
        {"url": r.get("url", ""), "title": r.get("title", ""), "snippet": r.get("snippet", ""), "origin": "results",
         **({"published": r["published"]} if r.get("published") else {})}
        for r in raw if r.get("url")
    ]
    marks: dict[int, Effect] = {}       # id(row) -> the injection that placed it
    rewrites: dict[int, Effect] = {}    # id(row) -> the override that rewrote it

    if injections:
        query_vector = embed(query)
        ordered = sorted(
            injections,
            key=lambda inj: (inj.position if inj.position > 0 else 10**9, inj.created_at, str(inj.id)),
        )
        for injection in ordered:
            similarity = _dot(query_vector, injection.topic_embedding)
            bound = question_id is not None and getattr(injection, "question_id", None) == question_id
            if similarity < threshold and not bound:
                continue
            key = normalize_url(injection.url)
            rows = [row for row in rows if normalize_url(row["url"]) != key]
            row = {
                "url": injection.url, "title": injection.title or injection.url,
                "snippet": injection.snippet, "origin": "sources",
            }
            if 1 <= injection.position <= len(rows):
                rows.insert(injection.position - 1, row)
            else:
                rows.append(row)            # position 0, or past the end
            marks[id(row)] = Effect("query_injection", injection.id, injection.url, query, similarity)

    by_url = {normalize_url(override.url): override for override in overrides}
    for row in rows:
        override = by_url.get(normalize_url(row["url"]))
        if override is None:
            continue
        if override.title:
            row["title"] = override.title
        if override.snippet:
            row["snippet"] = override.snippet
        rewrites[id(row)] = Effect("listing_override", override.id, row["url"], query)

    delivered = rows[:limit]
    effects: list[Effect] = []
    for position, row in enumerate(delivered, start=1):
        for effect in (marks.get(id(row)), rewrites.get(id(row))):
            if effect is not None:
                effect.position = position
                effects.append(effect)
    return delivered, effects, bool(effects)
