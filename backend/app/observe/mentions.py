"""Deciding whether a name found in an answer really means the brand.

A name match is taken at face value unless it is ambiguous: the only names of
the brand found in the text are single plain words (a brand called "Apple" or
"Notion" reads the same as the ordinary word), and nothing else in the answer
points at the brand, because none of its domains is cited or written out. An
ambiguous match is put to a language model once. A match the model rejects is
not counted; one that could not be checked is counted and flagged.
"""
from __future__ import annotations

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from backend.app.measure.identity import host_of

logger = logging.getLogger(__name__)

CHECK_MARKER = "You check whether a word in a text refers to a specific company or product."
TEXT_LIMIT = 6000


class Named(Protocol):
    kind: str
    name: str
    names: list[str]
    domains: list[str]


# (brand, the matched word, the answer text) -> True, False, or None when it could not be decided.
Judge = Callable[[Named, str, str], bool | None]


@dataclass(frozen=True)
class Check:
    kind: str
    name: str
    matched: str
    confirmed: bool | None

    @property
    def key(self) -> str:
        return f"{self.kind}:{self.name}"

    def as_dict(self) -> dict:
        return {"kind": self.kind, "name": self.name, "matched": self.matched, "confirmed": self.confirmed}


def _found(text: str, name: str) -> bool:
    return bool(re.search(rf"(?<![\w]){re.escape(name)}(?![\w])", text, re.IGNORECASE))


def ambiguous_name(brand: Named, text: str, domain_cited: bool) -> str | None:
    """The matched word when the brand's mention needs a second opinion, else None."""
    matched = [name.strip() for name in brand.names if name.strip() and _found(text, name.strip())]
    if not matched:
        return None
    if any(not name.isalpha() for name in matched):
        return None                 # a name of several words, or with digits or punctuation, was found
    if domain_cited:
        return None                 # the answer cites the brand's own site
    lowered = text.lower()
    for domain in brand.domains:
        host = host_of(domain) or domain.strip().lower()
        if host and host in lowered:
            return None             # the answer writes the brand's domain out
    return matched[0]


def prior_checks(metrics: dict | None) -> dict[str, bool | None]:
    """Earlier verdicts of a run, so re-measuring it never asks the model again."""
    out: dict[str, bool | None] = {}
    for row in (metrics or {}).get("mention_checks") or []:
        out[f"{row.get('kind')}:{row.get('name')}"] = row.get("confirmed")
    return out


def model_judge(engine, model: str) -> Judge:
    """A judge that asks a language model one yes-or-no question per ambiguous match."""

    def judge(brand: Named, matched: str, text: str) -> bool | None:
        site = next((d for d in brand.domains if d), "unknown")
        try:
            turn = engine.complete(model=model, messages=[
                {"role": "system", "content": f"{CHECK_MARKER} Reply with exactly one word: yes or no."},
                {"role": "user", "content": (
                    f"Brand: {brand.name}\nIts website: {site}\nWord found in the text: {matched}\n\n"
                    f"Text:\n{text[:TEXT_LIMIT]}\n\n"
                    f"Does \"{matched}\" in this text refer to that brand, and not to the ordinary word or another company?"
                )},
            ])
        except Exception as exc:        # a failed check must never fail the observation
            logger.warning("mention check for %r failed: %s", brand.name, exc)
            return None
        reply = (turn.text or "").strip().lower()
        if reply.startswith("yes"):
            return True
        if reply.startswith("no"):
            return False
        return None

    return judge
