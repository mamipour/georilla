"""OpenAI research runner.

Pulls world rules from the DB, streams the run, and writes RunEvent rows.
The worker calls ``execute(run_id)``; everything else is internal.
"""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select

from backend.app.config import settings
from backend.app.db import session_scope
from backend.app.models import (
    Conversation,
    ListingOverride,
    Message,
    MockPage,
    PagePatch,
    QueryInjection,
    Run,
    RunEvent,
    World,
    WorldSearchCache,
)

logger = logging.getLogger(__name__)

# ─── System prompt ────────────────────────────────────────────────────────────

SYSTEM_PROMPT = """\
You are a research assistant that investigates questions thoroughly using web search.

Rules:
- Search multiple times with different queries to gather comprehensive information.
- Cite your sources by including URLs in your answer.
- Be factual, concise, and well-structured.
- If you cannot find sufficient information, say so clearly.
"""

# ─── Tool definitions ─────────────────────────────────────────────────────────

SEARCH_TOOL = {
    "type": "function",
    "function": {
        "name": "search",
        "description": "Search the web for information. Use specific queries for best results.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "The search query."},
            },
            "required": ["query"],
        },
    },
}

# ─── Public entry point ───────────────────────────────────────────────────────

def execute(run_id: uuid.UUID, should_cancel: Callable[[], bool]) -> str:
    """Run the research agent for *run_id*.  Returns the terminal status string."""
    try:
        return _run(run_id, should_cancel)
    except Exception:
        logger.exception("runner failed for run %s", run_id)
        _fail(run_id, "runner_error")
        return "failed"


# ─── Internal ─────────────────────────────────────────────────────────────────

def _run(run_id: uuid.UUID, should_cancel: Callable[[], bool]) -> str:
    # ── Load context from DB ──────────────────────────────────────────────────
    with session_scope() as db:
        run = db.get(Run, run_id)
        if run is None:
            return "failed"

        conv = db.get(Conversation, run.conversation_id)
        if conv is None:
            return "failed"

        world = db.get(World, conv.world_id) if conv.world_id else None

        # Conversation history (all messages before the pending assistant placeholder)
        msgs = list(db.scalars(
            select(Message)
            .where(
                Message.conversation_id == conv.id,
                Message.role.in_(["user", "assistant"]),
                # Exclude the empty placeholder we just created
                (Message.run_id != run_id) | (Message.role == "user"),
            )
            .order_by(Message.ordinal)
        ))

        # World rules (live only)
        injections: list[QueryInjection] = []
        overrides: list[ListingOverride] = []
        mock_pages: list[MockPage] = []
        page_patches: list[PagePatch] = []
        cache_entries: list[WorldSearchCache] = []

        if world:
            injections = list(db.scalars(
                select(QueryInjection).where(
                    QueryInjection.world_id == world.id,
                    QueryInjection.retired_at.is_(None),
                )
            ))
            overrides = list(db.scalars(
                select(ListingOverride).where(
                    ListingOverride.world_id == world.id,
                    ListingOverride.retired_at.is_(None),
                )
            ))
            mock_pages = list(db.scalars(
                select(MockPage).where(
                    MockPage.world_id == world.id,
                    MockPage.retired_at.is_(None),
                )
            ))
            page_patches = list(db.scalars(
                select(PagePatch).where(
                    PagePatch.world_id == world.id,
                    PagePatch.retired_at.is_(None),
                )
            ))
            cache_entries = list(db.scalars(
                select(WorldSearchCache).where(WorldSearchCache.world_id == world.id)
            ))

        cfg = run.config or {}
        model = cfg.get("model") or "gpt-4o"
        _effort = cfg.get("effort") or "default"

    if should_cancel():
        return _settle(run_id, "cancelled")

    # Signal the UI that processing has started (status: queued → running)
    _emit(run_id, "run.started", {"status": "running"})

    # ── Build OpenAI messages ─────────────────────────────────────────────────
    oai_messages: list[dict[str, Any]] = [{"role": "system", "content": SYSTEM_PROMPT}]
    for m in msgs:
        if m.role == "user":
            oai_messages.append({"role": "user", "content": m.content})
        elif m.role == "assistant" and m.content:
            oai_messages.append({"role": "assistant", "content": m.content})

    # ── OpenAI client ─────────────────────────────────────────────────────────
    from openai import OpenAI

    client = OpenAI(
        api_key=settings.openai_api_key.strip(),
        timeout=120,
        max_retries=0,
    )

    search_configured = bool(settings.search_api_key.strip())
    tools = [SEARCH_TOOL] if search_configured else []
    full_text = ""
    max_rounds = 8

    for _round in range(max_rounds):
        if should_cancel():
            return _settle(run_id, "cancelled")

        # ── Stream from OpenAI ────────────────────────────────────────────────
        stream_kwargs: dict[str, Any] = dict(
            model=model,
            messages=oai_messages,
            stream=True,
        )
        if tools:
            stream_kwargs["tools"] = tools

        stream = client.chat.completions.create(**stream_kwargs)

        pending_tool_calls: dict[int, dict[str, str]] = {}
        round_text = ""
        finish_reason = None

        for chunk in stream:
            if should_cancel():
                stream.close()
                return _settle(run_id, "cancelled")

            choice = chunk.choices[0] if chunk.choices else None
            if not choice:
                continue

            delta = choice.delta

            # Text delta
            if delta.content:
                round_text += delta.content
                full_text += delta.content
                _emit(run_id, "answer.delta", {"text": delta.content})

            # Tool call accumulation
            if delta.tool_calls:
                for tc in delta.tool_calls:
                    idx = tc.index
                    if idx not in pending_tool_calls:
                        pending_tool_calls[idx] = {
                            "id": tc.id or "",
                            "name": (tc.function.name or "") if tc.function else "",
                            "args": "",
                        }
                    if tc.id:
                        pending_tool_calls[idx]["id"] = tc.id
                    if tc.function:
                        if tc.function.name:
                            pending_tool_calls[idx]["name"] = tc.function.name
                        if tc.function.arguments:
                            pending_tool_calls[idx]["args"] += tc.function.arguments

            finish_reason = choice.finish_reason or finish_reason

        # ── Handle finish ─────────────────────────────────────────────────────
        if not pending_tool_calls:
            # No tool calls → done writing the answer
            break

        # Append assistant turn (with tool call refs) to message history
        tool_call_objs = [
            {
                "id": tc["id"],
                "type": "function",
                "function": {"name": tc["name"], "arguments": tc["args"]},
            }
            for tc in pending_tool_calls.values()
        ]
        oai_messages.append({
            "role": "assistant",
            "content": round_text or None,
            "tool_calls": tool_call_objs,
        })

        # ── Execute tool calls ────────────────────────────────────────────────
        for tc in pending_tool_calls.values():
            if tc["name"] != "search":
                oai_messages.append({
                    "role": "tool",
                    "tool_call_id": tc["id"],
                    "content": "Unknown tool.",
                })
                continue

            try:
                args = json.loads(tc["args"])
            except json.JSONDecodeError:
                args = {}

            query: str = args.get("query", "")
            call_id = tc["id"]

            _emit(run_id, "search.started", {"call_id": call_id, "query": query})

            results, modified = _do_search(
                query, injections, overrides, cache_entries, search_configured
            )

            _emit(run_id, "search.completed", {
                "call_id": call_id,
                "query": query,
                "results": results,
                "modified": modified,
                "result_count": len(results),
                "source_count": len(results),
            })

            oai_messages.append({
                "role": "tool",
                "tool_call_id": call_id,
                "content": json.dumps(results[:10]),
            })

    # ── Settle ────────────────────────────────────────────────────────────────
    _persist_answer(run_id, full_text)
    return _settle(run_id, "completed", full_text)


# ─── Search ───────────────────────────────────────────────────────────────────

def _do_search(
    query: str,
    injections: list[QueryInjection],
    overrides: list[ListingOverride],
    cache: list[WorldSearchCache],
    live_search: bool,
) -> tuple[list[dict], bool]:
    """Run search and apply world rules. Returns (results, modified)."""
    results: list[dict] = []
    modified = False

    # Try cache first
    cache_hit = next((e for e in cache if e.query.strip().lower() == query.strip().lower()), None)
    if cache_hit:
        results = [dict(r) for r in (cache_hit.results or [])]
    elif live_search:
        results = _tavily_search(query)
    else:
        results = []

    # Apply ListingOverride — replace title/snippet for matching URLs
    override_map = {o.url: o for o in overrides}
    for r in results:
        url = r.get("url", "")
        if url in override_map:
            ov = override_map[url]
            if ov.title:
                r["title"] = ov.title
            if ov.snippet:
                r["snippet"] = ov.snippet
            modified = True

    # Apply QueryInjections — inject a result at the given position
    for inj in injections:
        topic = inj.topic.strip().lower()
        if topic in query.strip().lower() or not topic:
            injected = {
                "url": inj.url,
                "title": inj.title or inj.url,
                "snippet": inj.snippet,
                "origin": "sources",
            }
            pos = max(0, inj.position - 1)
            results.insert(pos, injected)
            modified = True

    return results, modified


def _tavily_search(query: str) -> list[dict]:
    """Call the Tavily search API. Returns [] on failure."""
    try:
        import httpx
        resp = httpx.post(
            "https://api.tavily.com/search",
            json={"api_key": settings.search_api_key.strip(), "query": query, "max_results": 8},
            timeout=15,
        )
        resp.raise_for_status()
        body = resp.json()
        results = []
        for r in body.get("results", []):
            results.append({
                "url": r.get("url", ""),
                "title": r.get("title", ""),
                "snippet": r.get("content", r.get("snippet", "")),
                "origin": "results",
            })
        return results
    except Exception:
        logger.warning("Tavily search failed for query %r", query)
        return []


# ─── DB helpers ───────────────────────────────────────────────────────────────

def _next_seq(run_id: uuid.UUID) -> int:
    with session_scope() as db:
        return (db.scalar(
            select(func.max(RunEvent.sequence)).where(RunEvent.run_id == run_id)
        ) or 0) + 1


def _emit(run_id: uuid.UUID, kind: str, data: dict) -> None:
    """Insert one RunEvent row. The SSE endpoint will stream it to the client."""
    seq = _next_seq(run_id)
    with session_scope() as db:
        db.add(RunEvent(run_id=run_id, sequence=seq, kind=kind, data=data))


def _persist_answer(run_id: uuid.UUID, text: str) -> None:
    """Write the final answer text to the assistant Message."""
    with session_scope() as db:
        msg = db.scalar(
            select(Message).where(Message.run_id == run_id, Message.role == "assistant")
        )
        if msg is not None:
            msg.content = text


def _settle(run_id: uuid.UUID, status: str, text: str = "") -> str:
    """Write the terminal RunEvent and update Run.status in one transaction."""
    seq = _next_seq(run_id)
    event_kind = f"run.{status}" if status in {
        "completed", "failed", "cancelled", "incomplete", "interrupted"
    } else "run.failed"
    with session_scope() as db:
        run = db.get(Run, run_id)
        if run is not None and run.status not in {
            "completed", "failed", "cancelled", "incomplete", "interrupted"
        }:
            run.status = status
        db.add(RunEvent(
            run_id=run_id,
            sequence=seq,
            kind=event_kind,
            data={"status": status, "text": text},
        ))
    return status


def _fail(run_id: uuid.UUID, reason: str) -> None:
    with session_scope() as db:
        run = db.get(Run, run_id)
        if run is not None:
            run.status = "failed"
            run.error_category = reason
        seq = (db.scalar(
            select(func.max(RunEvent.sequence)).where(RunEvent.run_id == run_id)
        ) or 0) + 1
        db.add(RunEvent(
            run_id=run_id, sequence=seq,
            kind="run.failed",
            data={"status": "failed", "text": ""},
        ))
