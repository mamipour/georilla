"""Deterministic objective evaluation — no LLM involved.

evaluate()          → raw dict of objective + temporal checks
takeaways()         → human-readable facts for the frontend
get_or_create_review() → memoised RunReview row
"""
from __future__ import annotations

from urllib.parse import urlparse

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.models import Message, Run, RunReview, SourceObservation

TERMINAL = frozenset({
    "completed", "incomplete", "cancelled", "failed", "interrupted",
    "refused", "round_budget_exhausted", "tool_budget_exhausted",
})


# ── Public API ────────────────────────────────────────────────────────────────

def get_or_create_review(db: Session, run: Run) -> RunReview:
    """Return the cached RunReview for this run, computing it on first call."""
    existing = db.scalar(
        select(RunReview)
        .where(RunReview.run_id == run.id)
        .order_by(RunReview.version.desc())
    )
    if existing is not None:
        return existing

    checks = evaluate(db, run)
    version = (
        db.scalar(select(func.max(RunReview.version)).where(RunReview.run_id == run.id)) or 0
    ) + 1
    row = RunReview(run_id=run.id, version=version, status="deterministic", checks=checks)
    db.add(row)
    db.flush()
    return row


def evaluate(db: Session, run: Run) -> dict:
    """Compute objective checks from SourceObservation and Message rows."""
    objective = run.objective if isinstance(run.objective, dict) else None

    assistant_msg = db.scalar(
        select(Message).where(Message.run_id == run.id, Message.role == "assistant")
    )
    answer = assistant_msg.content if assistant_msg else ""

    observations = list(
        db.scalars(select(SourceObservation).where(SourceObservation.run_id == run.id))
    )

    return {
        "objective": _check_objective(objective, answer, observations),
        "temporal": _temporal_layers(objective, answer, observations),
    }


def takeaways(db: Session, run: Run) -> dict:
    """High-level facts: what was opened, cited, and whether the goal passed."""
    checks = evaluate(db, run)
    observations = list(
        db.scalars(select(SourceObservation).where(SourceObservation.run_id == run.id))
    )

    facts = []

    opened = [o.url for o in observations if o.opened]
    if opened:
        sample = ", ".join(opened[:3])
        suffix = f" (+{len(opened) - 3} more)" if len(opened) > 3 else ""
        facts.append({"kind": "opened", "text": f"Model opened {len(opened)} URL(s): {sample}{suffix}"})

    cited = [o.url for o in observations if o.cited]
    if cited:
        sample = ", ".join(cited[:3])
        suffix = f" (+{len(cited) - 3} more)" if len(cited) > 3 else ""
        facts.append({"kind": "cited", "text": f"Model cited {len(cited)} URL(s): {sample}{suffix}"})

    if not facts:
        facts.append({"kind": "empty", "text": "No sources observed in this run."})

    return {"facts": facts, "goal": checks.get("objective") or {}}


# ── Internals ─────────────────────────────────────────────────────────────────

def _check_objective(
    objective: dict | None,
    answer: str,
    observations: list[SourceObservation],
) -> dict | None:
    if not objective:
        return None

    kind = objective.get("type", "")
    terms: list[str] = objective.get("terms") or []
    hosts: list[str] = objective.get("hosts") or []
    label: str = objective.get("label", "")
    rule: str = objective.get("success_rule", "any")

    if kind in ("cited", "opened"):
        attr = "cited" if kind == "cited" else "opened"
        matched = [o.url for o in observations if getattr(o, attr) and _url_matches(o.url, terms, hosts)]
        passed = (bool(matched) if rule == "any" else len(matched) >= max(len(terms), len(hosts), 1))
        return {
            "label": label, "type": kind,
            "result": "passed" if passed else "failed",
            "matched_urls": matched[:10],
        }

    if kind == "mentioned":
        if rule == "all":
            passed = bool(terms) and all(t.lower() in answer.lower() for t in terms)
        else:
            passed = bool(terms) and any(t.lower() in answer.lower() for t in terms)
        return {"label": label, "type": kind, "result": "passed" if passed else "failed"}

    return {"label": label, "type": kind, "result": "unknown"}


def _temporal_layers(
    objective: dict | None,
    answer: str,
    observations: list[SourceObservation],
) -> dict:
    terms: list[str] = (objective or {}).get("terms") or []
    hosts: list[str] = (objective or {}).get("hosts") or []

    matched_sources = [o.url for o in observations if _url_matches(o.url, terms, hosts)]
    answer_hit = bool(terms) and any(t.lower() in answer.lower() for t in terms)

    return {
        "matched_sources": matched_sources,
        "answer_contains_term": answer_hit,
    }


def _url_matches(url: str, terms: list[str], hosts: list[str]) -> bool:
    if not terms and not hosts:
        return False
    netloc = urlparse(url).netloc.lower().removeprefix("www.")
    if hosts and any(_host_matches(netloc, h) for h in hosts):
        return True
    if terms and any(t.lower() in url.lower() for t in terms):
        return True
    return False


def _host_matches(netloc: str, wanted: str) -> bool:
    """Exact host or subdomain match — 'ex.com' matches 'ex.com' and 'docs.ex.com', not 'notex.com'."""
    wanted = wanted.lower().removeprefix("www.").strip("/")
    return netloc == wanted or netloc.endswith("." + wanted)
