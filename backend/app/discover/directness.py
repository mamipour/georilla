"""How directly a question points at the business.

- direct: the text names the brand, one of its aliases or one of its domains;
- adjacent: it names the category of one of the project's Offerings, not the brand;
- indirect: it names neither.

Adjacent and indirect can only be told apart when the project has Offering
terms. Without any, a question that does not name the brand has no directness.
"""
from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.measure.identity import host_of
from backend.app.models import Offering, Project, Question


def _phrase(phrase: str, *, plural: bool) -> re.Pattern | None:
    words = phrase.split()
    if not words:
        return None
    body = r"\s+".join(re.escape(word) for word in words)
    # "flour" also matches "flours"; "mixes" also matches "mix".
    ending = r"(?:e?s)?" if plural else ""
    return re.compile(rf"(?<![\w]){body}{ending}(?![\w])", re.IGNORECASE)


def names_any(text: str, phrases: list[str], *, plural: bool = False) -> bool:
    for phrase in phrases:
        forms = [phrase]
        if plural:
            lowered = phrase.strip().lower()
            if lowered.endswith("es") and len(lowered) > 4:
                forms.append(phrase.strip()[:-2])
            if lowered.endswith("s") and len(lowered) > 3:
                forms.append(phrase.strip()[:-1])
        for form in forms:
            pattern = _phrase(form, plural=plural)
            if pattern is not None and pattern.search(text):
                return True
    return False


def brand_names(project: Project) -> list[str]:
    names = [project.name, *(project.aliases or [])]
    hosts = [host_of(domain) for domain in [project.website_url, *(project.extra_domains or [])]]
    return [name for name in [*names, *hosts] if name and name.strip()]


def offering_terms(db: Session, project_id) -> list[str]:
    terms: list[str] = []
    for offering in db.scalars(select(Offering).where(Offering.project_id == project_id, Offering.archived_at.is_(None))):
        terms.extend(str(term) for term in offering.terms or [] if str(term).strip())
    return terms


def directness(text: str, brand: list[str], terms: list[str]) -> str | None:
    if names_any(text, brand):
        return "direct"
    if not terms:
        return None
    return "adjacent" if names_any(text, terms, plural=True) else "indirect"


def recompute(db: Session, project: Project) -> int:
    """Set the directness of every Question of the project. Called when the brand's names or
    the Offerings' terms change. No model call."""
    brand, terms = brand_names(project), offering_terms(db, project.id)
    changed = 0
    for question in db.scalars(select(Question).where(Question.project_id == project.id)):
        value = directness(question.text, brand, terms)
        if question.directness != value:
            question.directness = value
            changed += 1
    db.flush()
    return changed
