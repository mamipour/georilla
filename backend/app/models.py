"""ORM models for the Georilla refactor.

Entity map
──────────
Core
  User              auth identity
  Project           top-level workspace (owned by a User)

World cluster       — what "context" means when running a conversation
  World             named context attached to a Project
  QueryInjection    injects a URL into results when a query matches a topic (embedding similarity)
  ListingOverride   overrides title/snippet for a URL whenever it appears in any result
  PagePatch         transforms the fetched content of a real page via an LLM prompt
  MockPage          synthetic page for a URL that does not exist on the real web
  WorldSearchCache  cached live search results per (world, query)
  WorldEffect       audit row: one rule applied during one run

Auth / session
  SessionToken      one active browser session
  LoginAttempt      rate-limiting table (every attempt, success or failure)

Background work
  Job               generic queue row (snapshot fetch, analyst re-run, …)

Conversation cluster
  Conversation      thread, always bound to a World
  Message           user/assistant turn inside a Conversation
  Run               one execution attempt inside a Conversation
  RunEvent          streamed events from the model (SSE cursor source)
  SourceObservation URL the model encountered — searched, opened, or cited
  RunReview         deterministic objective check stored after run completes
  SubmissionKey     idempotency for POST /messages (prevents double-submit)
  Snapshot          fetched real page content (project-scoped cache)

Versioning
──────────
Rule rows (QueryInjection, ListingOverride, PagePatch, MockPage) are immutable.
Editing one inserts a new row with `replaces_id` pointing at the old row and
sets `retired_at` on the old row.  Turning a rule off sets `retired_at`;
turning it back on inserts a copy.  A rule is *live* when `retired_at IS NULL`.
WorldEffect.rule_id therefore always points at the exact content a run saw.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db import Base


def new_id() -> uuid.UUID:
    return uuid.uuid4()


def live_unique(name: str, *columns: str) -> Index:
    """Unique among live rows only, so retired rows never block a re-create."""
    return Index(name, *columns, unique=True, postgresql_where=text("retired_at IS NULL"))


# ─────────────────────────────────────────────────────────────────────────────
# Core
# ─────────────────────────────────────────────────────────────────────────────

class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SessionToken(Base):
    """One active browser session per row. token_hash = sha256(raw_token)."""

    __tablename__ = "session_tokens"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class LoginAttempt(Base):
    """Rate-limiting table — one row per login attempt regardless of outcome."""

    __tablename__ = "login_attempts"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    username: Mapped[str] = mapped_column(String(64), index=True)
    ip: Mapped[str] = mapped_column(String(45))     # IPv6-safe
    success: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    owner_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    website_url: Mapped[str] = mapped_column(String(500))
    description: Mapped[str] = mapped_column(String(4000), default="")
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Job(Base):
    """Generic background job — used for snapshot fetches, analyst re-runs, etc."""

    __tablename__ = "jobs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    kind: Mapped[str] = mapped_column(String(40), index=True)   # "snapshot_fetch" | "analyst_review"
    status: Mapped[str] = mapped_column(String(20), default="queued")  # queued|running|done|failed
    owner_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"), index=True)
    payload: Mapped[dict | None] = mapped_column(JSONB)
    result: Mapped[dict | None] = mapped_column(JSONB)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


# ─────────────────────────────────────────────────────────────────────────────
# World cluster
# ─────────────────────────────────────────────────────────────────────────────

class World(Base):
    """Named search/page context attached to a Project.

    Every Project gets a default World on creation so Conversation.world_id
    is never null.
    """

    __tablename__ = "worlds"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    project_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("projects.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    # Soft-delete. Rules, runs and effects under an archived world are kept for audit.
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class QueryInjection(Base):
    """Injects a URL into a world's search results when a query is relevant.

    The user defines a topic (natural language) and the URL they want to
    appear for that topic, how it should be presented (title + snippet), and
    at what position.

    At query time:
      1. Embed the incoming query with all-MiniLM-L6-v2.
      2. Cosine-compare against each live injection's `topic_embedding`.
      3. Injections above `settings.embedding_threshold` fire: the URL is
         inserted at `position` (or appended when position is 0 or past the
         end).  Each firing is recorded as a WorldEffect.

    Answers the GEO research question:
      "If I appeared at position N for queries about X saying Y,
       would the AI mention me?"
    """

    __tablename__ = "query_injections"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    world_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("worlds.id"), index=True)

    # Natural-language description of the queries this targets,
    # e.g. "best pricing software for startups".
    topic: Mapped[str] = mapped_column(Text)

    # Embedding of `topic`, computed synchronously on insert (local model, ~ms).
    topic_embedding: Mapped[list[float]] = mapped_column(Vector(384))

    # What gets injected and how it reads in the result list
    url: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text, default="")
    snippet: Mapped[str] = mapped_column(Text, default="")

    # 1-based position in the result list (1 = top). 0 means append.
    position: Mapped[int] = mapped_column(Integer, default=1)

    # Versioning — see module docstring
    replaces_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("query_injections.id"))
    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ListingOverride(Base):
    """Overrides how a specific URL is presented whenever it appears in results.

    URL-keyed. Applied after live search and after QueryInjections, to every
    result row whose URL matches. Does not affect *whether* the URL appears,
    only how it reads once it does.

    Answers: "I already rank — does a better title/snippet get me cited more?"
    """

    __tablename__ = "listing_overrides"
    __table_args__ = (live_unique("uq_listing_override_live", "world_id", "url"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    world_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("worlds.id"), index=True)

    url: Mapped[str] = mapped_column(Text)

    # Empty string keeps the original value from the search result
    title: Mapped[str] = mapped_column(Text, default="")
    snippet: Mapped[str] = mapped_column(Text, default="")

    replaces_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("listing_overrides.id"))
    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PagePatch(Base):
    """Transforms the fetched content of a real page when the model opens it.

    Applied by exact URL match. At serve time the LLM receives the original
    fetched text plus `prompt` and produces the version the model reads.
    The prompt can inject, transform, or remove content.

    Answers: "If my page contained paragraph X, would the AI cite me differently?"
    """

    __tablename__ = "page_patches"
    __table_args__ = (live_unique("uq_page_patch_live", "world_id", "url"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    world_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("worlds.id"), index=True)

    url: Mapped[str] = mapped_column(Text)

    # e.g. "append this paragraph: ...", "remove any mention of X",
    #      "rewrite the pricing section to emphasise value".
    prompt: Mapped[str] = mapped_column(Text)

    replaces_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("page_patches.id"))
    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MockPage(Base):
    """A synthetic page for a URL that does not exist on the real web.

    When the model opens a URL matching a live MockPage, `content` is served
    instead of fetching.  A mock URL never appears in live search results on
    its own — pair it with a QueryInjection for the same `url` to put it in
    front of the model.

    Answers: "What if we had a page at /compare that said X?"
    """

    __tablename__ = "mock_pages"
    __table_args__ = (live_unique("uq_mock_page_live", "world_id", "url"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    world_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("worlds.id"), index=True)

    url: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text, default="")
    content: Mapped[str] = mapped_column(Text)

    replaces_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("mock_pages.id"))
    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class WorldSearchCache(Base):
    """Cached live search results for one (world, query) pair.

    The first run that searches `query` inside a world stores the raw results
    here; later runs reuse them so the only variable between runs is the rules.
    Rules are applied on top at serve time and never written back into this row.
    """

    __tablename__ = "world_search_cache"
    __table_args__ = (UniqueConstraint("world_id", "query", name="uq_world_search_cache"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    world_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("worlds.id"), index=True)

    query: Mapped[str] = mapped_column(Text)

    # Raw list of {url, title, snippet} as returned by the search API
    results: Mapped[list] = mapped_column(JSONB, default=list)

    # "live" = captured from the search API, "manual" = hand-seeded by the user
    source: Mapped[str] = mapped_column(String(20), default="live")

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class WorldEffect(Base):
    """One rule applied during one run — the audit trail for "what did the model see".

    Written by the runner every time a QueryInjection fires, a ListingOverride
    rewrites a row, a PagePatch transforms a page, or a MockPage is served.
    `rule_id` is deliberately not a foreign key: it points at an immutable rule
    row that may since have been retired, and the effect must outlive it.
    """

    __tablename__ = "world_effects"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    run_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("runs.id"), index=True)

    # "query_injection" | "listing_override" | "page_patch" | "mock_page"
    kind: Mapped[str] = mapped_column(String(40))
    rule_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)

    # Search-side effects carry the query; every effect carries the URL touched
    query: Mapped[str] = mapped_column(Text, default="")
    url: Mapped[str] = mapped_column(Text)

    # query_injection only: cosine score that cleared the threshold
    similarity: Mapped[float | None] = mapped_column(Float)
    # query_injection / listing_override: 1-based slot in the delivered list
    position: Mapped[int | None] = mapped_column(Integer)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# ─────────────────────────────────────────────────────────────────────────────
# Conversation cluster
# ─────────────────────────────────────────────────────────────────────────────

class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    project_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("projects.id"), index=True)

    # Always set — every conversation runs inside a world (the project's
    # default world unless the user picks another).
    world_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("worlds.id"), index=True)

    # NULL = root conversation; set to source conv id when created via /branches
    parent_conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("conversations.id", use_alter=True, name="fk_conversation_parent"), index=True
    )
    # The message in the parent conversation this branch forked from (NULL for roots).
    branch_message_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, index=True)
    title: Mapped[str] = mapped_column(String(200), default="New conversation")
    model: Mapped[str] = mapped_column(String(80))
    effort: Mapped[str] = mapped_column(String(20), default="default")
    # Soft-delete. Messages, runs and events are kept so baselines keep resolving.
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (UniqueConstraint("conversation_id", "ordinal", name="uq_messages_ordinal"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("conversations.id"), index=True
    )
    run_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("runs.id"), index=True)
    ordinal: Mapped[int] = mapped_column(Integer)
    role: Mapped[str] = mapped_column(String(20))   # "user" | "assistant"
    content: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Run(Base):
    __tablename__ = "runs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("conversations.id"), index=True
    )
    status: Mapped[str] = mapped_column(String(40), default="queued")
    # "instrumented" = world rules applied; "native" = raw model, no world
    mode: Mapped[str] = mapped_column(String(20), default="instrumented")
    config: Mapped[dict] = mapped_column(JSONB, default=dict)
    # What the user wants to measure — see checks.normalize_objective for shape
    objective: Mapped[dict | None] = mapped_column(JSONB)
    # Pair with a prior run to compute deltas in takeaways
    baseline_run_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("runs.id", use_alter=True, name="fk_run_baseline"), index=True
    )
    usage: Mapped[dict | None] = mapped_column(JSONB)          # {prompt_tokens, completion_tokens}
    error_category: Mapped[str | None] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class RunEvent(Base):
    """One streamed event from the AI during a run — the raw SSE payload.

    `sequence` is a per-run monotonically increasing integer used as the
    SSE cursor (Last-Event-ID / ?after).  Clients reconnect with the last
    sequence they received and get only newer events.
    """

    __tablename__ = "run_events"
    __table_args__ = (UniqueConstraint("run_id", "sequence", name="uq_run_event_sequence"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    run_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("runs.id"), index=True)
    sequence: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(40))   # "search" | "open" | "message" | "tool_call" | …
    data: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SourceObservation(Base):
    """A URL the model encountered during a run — searched, opened, or both.

    Used to build /evidence and feed the deterministic review (checks.evaluate).
    """

    __tablename__ = "source_observations"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    run_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("runs.id"), index=True)

    url: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text, default="")
    snippet: Mapped[str] = mapped_column(Text, default="")

    # Which turn (message ordinal) this observation belongs to
    turn: Mapped[int] = mapped_column(Integer, default=0)
    # Sequence of the RunEvent that produced this observation
    sequence: Mapped[int] = mapped_column(Integer, default=0)

    # Did the model issue a read_page / open_page for this URL?
    opened: Mapped[bool] = mapped_column(Boolean, default=False)
    # Did the model cite this URL in its final answer?
    cited: Mapped[bool] = mapped_column(Boolean, default=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RunReview(Base):
    """Deterministic objective check stored after a run completes.

    `checks` is the full dict produced by checks.evaluate() — objective result,
    temporal layers (which layer first saw the target term), and attribution.
    version increments if the review is re-run (e.g. after objective is edited).
    """

    __tablename__ = "run_reviews"
    __table_args__ = (UniqueConstraint("run_id", "version", name="uq_run_review_version"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    run_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("runs.id"), index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(20), default="deterministic")
    checks: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SubmissionKey(Base):
    """Idempotency key for POST /conversations/{id}/messages.

    Prevents double-submits on network retry.  One key per (user, conversation)
    slot — reuse of the same key with different content is a 409 conflict.
    """

    __tablename__ = "submission_keys"
    __table_args__ = (UniqueConstraint("user_id", "key", name="uq_submission_user_key"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), index=True)
    conversation_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("conversations.id"), index=True)
    key: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    run_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("runs.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Snapshot(Base):
    """Fetched real page content — project-scoped cache shared across conversations."""

    __tablename__ = "snapshots"
    __table_args__ = (UniqueConstraint("project_id", "normalized_url", name="uq_snapshot_url"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    project_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("projects.id"), index=True)

    url: Mapped[str] = mapped_column(Text)
    normalized_url: Mapped[str] = mapped_column(Text)   # scheme+host lowercased, no fragment/trailing slash
    title: Mapped[str] = mapped_column(Text, default="")
    text: Mapped[str] = mapped_column(Text, default="")
    content_hash: Mapped[str] = mapped_column(String(64), default="")
    fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
