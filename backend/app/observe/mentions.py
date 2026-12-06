"""Deciding whether a name found in an answer really means the brand.

A name match is taken at face value unless it is ambiguous. It is ambiguous when
all of these hold:

- the only names of the brand found in the text are single plain words, written
  like an ordinary word would be ("Notion", "Linear"; not "HubSpot" or "3M");
- the text never uses the name the way a proper noun is used, capitalised in the
  middle of a sentence ("tools like Notion"): it appears only in lower case
  ("the notion that") or only where any word is capitalised, at the start of a
  sentence, line or list item;
- nothing else in the answer points at the brand: none of its domains is cited
  or written out.

An ambiguous match is put to a language model once. A match the model rejects is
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


def _distinctive(name: str) -> bool:
    """Several words, digits, punctuation or an inner capital: not something an ordinary word looks like."""
    return not name.isalpha() or name[1:] != name[1:].lower()


def _used_as_proper_noun(text: str, name: str) -> bool:
    """The name, capitalised as the brand writes it, directly after a lower-case word."""
    if not name[:1].isupper():
        return False                # a brand written in lower case cannot be told from the word by its case
    return bool(re.search(rf"[a-z,;]\*{{0,2}} \*{{0,2}}{re.escape(name)}(?![\w])", text))


def ambiguous_name(brand: Named, text: str, domain_cited: bool) -> str | None:
    """The matched word when the brand's mention needs a second opinion, else None."""
    matched = [name.strip() for name in brand.names if name.strip() and _found(text, name.strip())]
    if not matched:
        return None
    if any(_distinctive(name) or _used_as_proper_noun(text, name) for name in matched):
        return None
    if domain_cited:
        return None                 # the answer cites the brand's own site
    lowered = text.lower()
    for domain in brand.domains:
        host = host_of(domain) or domain.strip().lower()
        if host and host in lowered:
            return None             # the answer writes the brand's domain out
    return matched[0]


# ── Named, but not found ──────────────────────────────────────────────────────
#
# "I couldn't find any product called Acme" writes the brand's name, and so counts
# as a mention, but it says the engine knows nothing about the brand. That is told
# apart from "I couldn't find independent reviews of Acme", where the engine found
# the brand and missed something about it: the thing not found must be the brand
# itself, with only filler words between the two.

_NOT_FINDING = re.compile(
    r"(?:\b(?:(?:could|can|did|do|was|were|am|have|has)(?:\s+not|\s?n['’]t)|cannot|unable\s+to|not\s+able\s+to|fail(?:ed)?\s+to)\s+"
    r"(?:(?:been\s+)?able\s+to\s+)?(?:find|locate|identify|verify|confirm|see|have|turn\s+up|come\s+across)"
    r"|\b(?:no|nothing|not\s+any|without\s+any)"
    r"|\b(?:not|n['’]t)\s+(?:familiar|aware)(?:\s+(?:with|of))?"
    r"|\bnever\s+heard(?:\s+of)?)\s*$",
    re.IGNORECASE,
)
_FILLER = frozenset("""
a an any anything all at much more reliable specific credible verifiable verified solid clear real existing known exact exactly
information info details detail record records result results trace mention mentions evidence reference references data listing
about on for of regarding called named titled such by the name that this is matching online specifically directly
product company app service brand tool website site platform business startup software
""".split())
_NOT_EXISTING = re.compile(
    r"^[\"”’')\],]*\s*(?:(?:does|do|did)(?:\s+not|\s?n['’]t)|may\s+not|might\s+not)\s+(?:appear\s+to\s+|seem\s+to\s+)?(?:exist|be\s+a\s+real)",
    re.IGNORECASE,
)
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+|\n+")
_WORD = re.compile(r"[A-Za-z'’]+")
MAX_FILLER_WORDS = 10


def said_not_found(text: str, names: list[str]) -> bool:
    """Whether the answer says it could not find the brand itself: its name is the thing not found."""
    for sentence in _SENTENCE_END.split(text):
        for name in names:
            name = name.strip()
            if not name:
                continue
            for match in re.finditer(rf"(?<![\w]){re.escape(name)}(?![\w])", sentence, re.IGNORECASE):
                after = sentence[match.end():]
                if re.match(r"['’]s\b", after):
                    continue                # "couldn't find Acme's pricing": something about the brand, not the brand
                if _NOT_EXISTING.match(after):
                    return True
                words = [(m.group(0).lower(), m.start()) for m in _WORD.finditer(sentence[:match.start()])]
                # Walk back over filler words to the phrase that says nothing was found.
                cut = match.start()
                for word, start in reversed(words[-MAX_FILLER_WORDS:]):
                    if word not in _FILLER:
                        break
                    cut = start
                if _NOT_FINDING.search(sentence[:cut]):
                    return True
    return False


def prior_checks(metrics: dict | None) -> dict[str, bool | None]:
    """Earlier verdicts of a run, so re-measuring it never asks the model again."""
    out: dict[str, bool | None] = {}
    for row in (metrics or {}).get("mention_checks") or []:
        out[f"{row.get('kind')}:{row.get('name')}"] = row.get("confirmed")
    return out


def model_judge(engine, model: str, usage: dict[str, int] | None = None) -> Judge:
    """A judge that asks a language model one yes-or-no question per ambiguous match.

    Tokens spent are added to `usage`, so the caller can charge them to the run.
    """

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
        if usage is not None:
            for key, value in (turn.usage or {}).items():
                usage[key] = usage.get(key, 0) + int(value or 0)
        reply = (turn.text or "").strip().lower()
        if reply.startswith("yes"):
            return True
        if reply.startswith("no"):
            return False
        return None

    return judge
