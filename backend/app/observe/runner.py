"""Executing one observation run: ask a real engine once and record the answer.

The worker reaches this through ``adapters.runner.execute`` for every run whose
mode is "native". The provider's body is stored exactly as received before
anything is derived from it. The run then gets the same records a simulated run
gets (sources, citations, metrics, trace events), so every screen that shows a
simulated run can show a live one.
"""
from __future__ import annotations

import logging
import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from backend.app.adapters.engine import EngineError, cost_of
from backend.app.config import settings
from backend.app.db import session_scope
from backend.app.measure.citations import cited_numbers, parse_answer, source_shares
from backend.app.measure.identity import is_project_url
from backend.app.measure.sentences import SPLITTER_VERSION
from backend.app.models import (
    Competitor,
    Conversation,
    Message,
    Project,
    Run,
    RunCitation,
    RunEvent,
    RunMention,
    RunQuery,
    RunRawOutput,
    SourceObservation,
)
from backend.app.observe import targets
from backend.app.observe.extract import EXTRACTOR_VERSION, Extracted, ExtractionError, extract
from backend.app.observe.mentions import (
    Check,
    Judge,
    ambiguous_name,
    model_judge,
    prior_checks,
    said_not_found,
)

logger = logging.getLogger(__name__)

_EVENT_FOR_STATUS = {
    "completed": "run.completed", "refused": "run.refused", "incomplete": "run.incomplete",
    "cancelled": "run.cancelled", "failed": "run.failed", "interrupted": "run.interrupted",
}


@dataclass
class Brand:
    kind: str                       # "brand" | "competitor"
    name: str
    names: list[str]
    domains: list[str]
    competitor_id: uuid.UUID | None = None


def first_mention(text: str, names: list[str]) -> int | None:
    """Index of the earliest whole-word, case-insensitive match of any name."""
    best: int | None = None
    for name in names:
        name = name.strip()
        if not name:
            continue
        match = re.search(rf"(?<![\w]){re.escape(name)}(?![\w])", text, re.IGNORECASE)
        if match and (best is None or match.start() < best):
            best = match.start()
    return best


def rank_mentions(text: str, brands: list[Brand]) -> list[tuple[Brand, int]]:
    """Brands named in the text with their position: 1 = named first."""
    found = [(first_mention(text, brand.names), brand) for brand in brands]
    ordered = sorted(((index, brand) for index, brand in found if index is not None), key=lambda pair: pair[0])
    return [(brand, position) for position, (_, brand) in enumerate(ordered, start=1)]


def checked_mentions(
    text: str, brands: list[Brand], cited_domains: dict[str, bool],
    judge: Judge | None, prior: dict[str, bool | None] | None,
) -> tuple[list[tuple[Brand, int]], list[Check]]:
    """Mentions in order of first appearance, after ambiguous matches were checked.

    `prior` holds a run's earlier verdicts and is used before the judge. A match the
    judge rejects is dropped; one nobody could check is kept and recorded as unconfirmed.
    """
    kept: list[Brand] = []
    checks: list[Check] = []
    for brand, _ in rank_mentions(text, brands):
        key = f"{brand.kind}:{brand.name}"
        matched = ambiguous_name(brand, text, cited_domains.get(key, False))
        if matched is None:
            kept.append(brand)
            continue
        if prior is not None and key in prior:
            verdict = prior[key]
        else:
            verdict = judge(brand, matched, text) if judge else None
        checks.append(Check(brand.kind, brand.name, matched, verdict))
        if verdict is not False:
            kept.append(brand)
    return [(brand, position) for position, brand in enumerate(kept, start=1)], checks


def measure(
    extracted: Extracted, brands: list[Brand], *,
    judge: Judge | None = None, prior: dict[str, bool | None] | None = None,
) -> tuple[dict, list[tuple[int, int]], list[tuple[Brand, int]]]:
    """Metrics of a live answer, its (source number, sentence index) citations and its mentions."""
    registry = extracted.registry()
    sentences = parse_answer(extracted.text)
    shares = source_shares(sentences, set(registry))
    citations = cited_numbers(extracted.text, registry)
    own = next((b for b in brands if b.kind == "brand"), None)
    rivals = [b for b in brands if b.kind == "competitor"]
    own_numbers = {n for n, url in registry.items() if own and is_project_url(url, own.domains)}
    rival_numbers = {n for n, url in registry.items() if any(is_project_url(url, r.domains) for r in rivals)}
    cited = {number for number, _ in citations}
    cited_urls = [url for n, url in registry.items() if n in cited]
    cited_domains = {
        f"{b.kind}:{b.name}": any(is_project_url(url, b.domains) for url in cited_urls) for b in brands
    }
    mentions, checks = checked_mentions(extracted.text, brands, cited_domains, judge, prior)
    position = next((p for b, p in mentions if b.kind == "brand"), None)
    metrics = {
        "visibility_share": sum(share for n, share in shares.items() if n in own_numbers),
        "cited": bool(cited & own_numbers),
        "mentioned": position is not None,
        "mention_position": position,
        # Named, but only to say the engine could not find the brand: a mention that is not recognition.
        "not_found": bool(
            own and position is not None and not (cited & own_numbers) and said_not_found(extracted.text, own.names)
        ),
        "competitor_mentioned": any(b.kind == "competitor" for b, _ in mentions),
        "competitor_cited": bool(cited & rival_numbers),
        # Ambiguous name matches and what the check said: true, false, or null when it could not run.
        "mention_checks": [check.as_dict() for check in checks],
        "searched": extracted.searched,
        "searches": extracted.search_calls,
        "opens": 0,
        "failed_steps": extracted.failed_searches,
        "sentences": len(sentences),
        "splitter": SPLITTER_VERSION,
        "extractor": EXTRACTOR_VERSION,
    }
    return metrics, citations, mentions


def _check_model() -> str:
    return settings.mention_check_model or settings.models[0]


def _judge(usage: dict[str, int]) -> Judge | None:
    """The model that settles ambiguous name matches, when one can be reached."""
    from backend.app.adapters import engine

    if not engine.configured():
        return None
    return model_judge(engine.get_engine(), _check_model(), usage)


def project_brands(db: Session, project: Project) -> list[Brand]:
    """The project's own brand first, then each competitor."""
    brands = [Brand("brand", project.name, [project.name, *(project.aliases or [])],
                    [project.website_url, *(project.extra_domains or [])])]
    for rival in db.scalars(select(Competitor).where(
        Competitor.project_id == project.id, Competitor.archived_at.is_(None),
    ).order_by(Competitor.created_at, Competitor.id)):
        brands.append(Brand("competitor", rival.name, [rival.name, *(rival.aliases or [])],
                            list(rival.domains or []), rival.id))
    return brands


def owner_class(url: str, own: Brand, rivals: list[Brand]) -> str:
    if is_project_url(url, own.domains):
        return "own"
    if any(is_project_url(url, rival.domains) for rival in rivals):
        return "competitor"
    return "third_party"


def remeasure_project(db: Session, project_id: uuid.UUID) -> int:
    """Re-derive who is named and cited in every stored observation of a project.

    Called when the brand or the competitors change: mentions, owner classes and
    metrics depend on them, and are rebuilt from each run's stored raw body. The
    raw body, the answer text, the queries and the citations do not change.
    """
    project = db.get(Project, project_id)
    if project is None:
        return 0
    brands = project_brands(db, project)
    own, rivals = brands[0], brands[1:]
    rows = db.execute(
        select(Run, RunRawOutput).join(RunRawOutput, RunRawOutput.run_id == Run.id)
        .join(Conversation, Conversation.id == Run.conversation_id)
        .where(Conversation.project_id == project_id, Run.mode == "native", Run.status == "completed")
    ).all()
    count = 0
    for run, stored in rows:
        target = targets.get(stored.target)
        if target is None:
            continue
        try:
            extracted = extract(target.provider, stored.raw)
        except ExtractionError:
            logger.warning("observation %s: stored body no longer parses; left as it was", run.id)
            continue
        # Earlier verdicts are reused; a name that is newly ambiguous stays unconfirmed, with no model call here.
        metrics, _, mentions = measure(extracted, brands, prior=prior_checks(run.metrics))
        metrics["engine_target"] = run.engine_target
        metrics["forced_search"] = bool((run.metrics or {}).get("forced_search"))
        metrics["mention_check_usage"] = (run.metrics or {}).get("mention_check_usage")
        run.metrics = metrics
        db.execute(delete(RunMention).where(RunMention.run_id == run.id))
        for brand, position in mentions:
            db.add(RunMention(run_id=run.id, kind=brand.kind, name=brand.name,
                              competitor_id=brand.competitor_id, position=position))
        for observation in db.scalars(select(SourceObservation).where(SourceObservation.run_id == run.id)):
            observation.domain_class = owner_class(observation.url, own, rivals)
        count += 1
    return count


def execute_observation(run_id: uuid.UUID, should_cancel: Callable[[], bool]) -> str:
    from backend.app.adapters.runner import FINAL_STATUSES, Events

    with session_scope() as db:
        run = db.get(Run, run_id)
        conv = db.get(Conversation, run.conversation_id) if run else None
        project = db.get(Project, conv.project_id) if conv else None
        if run is None or conv is None or project is None:
            return "failed"
        target = targets.get(run.engine_target or "")
        forced = bool((run.config or {}).get("force_search")) and bool(target and target.can_force_search)
        question = db.scalar(select(Message.content).where(Message.run_id == run.id, Message.role == "user")) \
            or str((run.config or {}).get("question") or "")
        brands = project_brands(db, project)

    events = Events(run_id)
    raw: dict | None = None
    extracted = Extracted(status="failed")
    category: str | None = None

    if target is None:
        category = "unknown_engine_target"
    elif not targets.configured(target):
        category = "engine_target_not_configured"
    elif should_cancel():
        extracted.status = "cancelled"
    else:
        events.emit("run.started", {"status": "running", "engine_target": target.key})
        try:
            raw = targets.adapter_for(target).ask(question, force_search=forced)
            extracted = extract(target.provider, raw)
        except EngineError as exc:
            logger.warning("observation %s: provider failed: %s", run_id, exc)
            category = exc.category
        except ExtractionError as exc:
            logger.warning("observation %s: unreadable response: %s", run_id, exc)
            category = "unreadable_response"
        except Exception:
            logger.exception("observation %s failed", run_id)
            category = "runner_error"

    status = "failed" if category else extracted.status
    check_usage: dict[str, int] = {}
    metrics, citations, mentions = measure(
        extracted, brands, judge=_judge(check_usage) if status == "completed" else None,
    )
    # The name check is a separate, small model call: its tokens are kept apart from the engine's own.
    metrics["mention_check_usage"] = check_usage or None
    metrics["engine_target"] = target.key if target else None
    metrics["forced_search"] = forced
    by_query: dict[str, list] = {}
    for source in extracted.sources:
        if source.retrieved and source.retrieved_by:
            by_query.setdefault(source.retrieved_by, []).append(source)
    first_sequence: dict[int, int] = {}
    if status != "failed":
        for index, query in enumerate(extracted.queries):
            call_id = f"query-{index + 1}"
            events.emit("search.started", {"call_id": call_id, "query": query})
            rows = by_query.get(query, [])
            sequence = events.emit("search.completed", {
                "call_id": call_id, "query": query, "modified": False, "original": None,
                "results": [
                    {"position": position, "id": s.number, "url": s.url, "title": s.title or s.url,
                     "snippet": "", "origin": "results"}
                    for position, s in enumerate(rows, start=1)
                ],
                "result_count": len(rows), "source_count": len(rows),
            })
            for source in rows:
                first_sequence.setdefault(source.number, sequence)
        if extracted.text:
            events.emit("answer.delta", {"text": extracted.text})

    own = brands[0]
    rivals = brands[1:]
    cited = {number for number, _ in citations}
    registry = extracted.registry()
    model = target.model() if target else ""
    cost = extracted.provider_cost
    if cost is None and extracted.usage:
        cost = cost_of(model, extracted.usage)
    check_cost = cost_of(_check_model(), check_usage) if check_usage else None
    if check_cost is not None:
        cost = (cost or 0) + check_cost

    with session_scope() as db:
        run = db.get(Run, run_id, with_for_update=True)
        if run is None:
            return "failed"
        if run.status in FINAL_STATUSES:
            status = run.status
        run.status = status
        run.error_category = category
        run.usage = extracted.usage or None
        run.cost = cost
        run.metrics = metrics
        run.citation_registry = [{"id": s.number, "url": s.url, "title": s.title} for s in extracted.sources]
        run.heartbeat_at = datetime.now(UTC)
        if raw is not None:
            db.add(RunRawOutput(run_id=run_id, target=run.engine_target or "", raw=raw, extractor_version=EXTRACTOR_VERSION))
        answer = db.scalar(select(Message).where(Message.run_id == run_id, Message.role == "assistant"))
        if answer is not None:
            answer.content = extracted.text
        for position, query in enumerate(extracted.queries, start=1):
            db.add(RunQuery(run_id=run_id, position=position, query=query))
        for source in extracted.sources:
            db.add(SourceObservation(
                run_id=run_id, url=source.url, title=source.title, snippet="", turn=1,
                sequence=first_sequence.get(source.number, 0), opened=False,
                cited=source.number in cited, citation_number=source.number,
                domain_class=owner_class(source.url, own, rivals), retrieved_by=source.retrieved_by,
            ))
        for number, sentence_index in citations:
            db.add(RunCitation(run_id=run_id, citation_number=number, sentence_index=sentence_index, url=registry[number]))
        for brand, position in mentions:
            db.add(RunMention(run_id=run_id, kind=brand.kind, name=brand.name,
                              competitor_id=brand.competitor_id, position=position))
        db.add(RunEvent(
            run_id=run_id, sequence=events.next_sequence(),
            kind=_EVENT_FOR_STATUS.get(status, "run.failed"),
            data={"status": status, "text": extracted.text, "error_type": category,
                  "sources": run.citation_registry},
        ))
    if status == "completed" and extracted.queries:
        from backend.app.discover.mining import mine_after_run

        mine_after_run(project.id)
    return status
