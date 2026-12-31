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
  Snapshot          fetched real page content (per project, or pinned per Experiment)
  RunCitation       one [n] marker in a run's answer
  PagePatchOutput   stored result of a page patch for one version of a page

Observe cluster
  Competitor        another brand the project is compared with
  RunRawOutput      a provider's response exactly as received
  RunQuery          one search query a run issued
  RunMention        a brand named in a run's answer

Experiment cluster
  Question            a customer question, entered by hand until Discover exists
  Experiment          the same Questions run N times in a baseline and a treatment world
  ExperimentSearchPin raw search results shared by every run of an Experiment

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
from datetime import date, datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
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

EMPTY_LIST = text("'[]'::jsonb")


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
    # Other names the brand goes by, and domains besides website_url that count as the project.
    aliases: Mapped[list] = mapped_column(JSONB, default=list, server_default=EMPTY_LIST)
    extra_domains: Mapped[list] = mapped_column(JSONB, default=list, server_default=EMPTY_LIST)
    # Observe: which engine targets this project runs on (empty = every configured
    # one), how many runs per question per batch, and the daily schedule.
    engine_targets: Mapped[list] = mapped_column(JSONB, default=list, server_default=EMPTY_LIST)
    observe_k: Mapped[int] = mapped_column(Integer, default=5, server_default=text("5"))
    schedule_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    next_observation_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Observation runs this project may queue per day; scheduled batches stop at it.
    daily_run_cap: Mapped[int] = mapped_column(Integer, default=200, server_default=text("200"))
    # Make every observation search the web, where the engine's API allows it.
    observe_force_search: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    # Bridge: when the graph was last built, and a digest of what it was built from.
    bridge_built_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    bridge_fingerprint: Mapped[str | None] = mapped_column(String(64))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Job(Base):
    """Background work that is not a run: Discover's reading of a site and generation of questions."""

    __tablename__ = "jobs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    kind: Mapped[str] = mapped_column(String(40), index=True)   # "discover_offerings" | "discover_questions"
    status: Mapped[str] = mapped_column(String(20), default="queued")  # queued|running|done|failed
    owner_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"), index=True)
    project_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("projects.id"), index=True)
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
    __table_args__ = (
        Index("uq_world_default", "project_id", unique=True, postgresql_where=text("is_default")),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    project_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("projects.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    # The project's default world cannot be archived; runs that apply no rules use it.
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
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

    # The Question whose runs this applies to. NULL applies to any run whose search matches the topic.
    question_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("questions.id"), index=True)
    # The page is in the results today, and `title` and `snippet` say how it reads there. An
    # Experiment then shows it on the baseline side too, so that only a rewording differs.
    on_both_sides: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))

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
    # "explore" = a chat the user opened; "system" = a single-turn conversation
    # created for one Experiment run, hidden from the conversation list.
    kind: Mapped[str] = mapped_column(String(20), default="explore", server_default=text("'explore'"))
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
    # Usage priced with settings.model_prices; NULL when the model has no price.
    cost: Mapped[float | None] = mapped_column(Numeric(12, 6))
    error_category: Mapped[str | None] = mapped_column(String(40))
    # The real engine a "native" run asks, e.g. "chatgpt:openai-api"; NULL for simulated runs.
    engine_target: Mapped[str | None] = mapped_column(String(60))
    # Experiment bookkeeping — all NULL for a run started from a chat.
    question_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("questions.id"), index=True)
    experiment_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("experiments.id"), index=True)
    condition: Mapped[str | None] = mapped_column(String(20))   # "baseline" | "treatment"
    repetition: Mapped[int | None] = mapped_column(Integer)
    # Citation registry: [{"id": 1, "url": ..., "title": ...}] in order of first delivery.
    citation_registry: Mapped[list | None] = mapped_column(JSONB)
    # {visibility_share, cited, mentioned, sentences, splitter, failed_steps}
    metrics: Mapped[dict | None] = mapped_column(JSONB)
    # Written by the worker while the run executes; a stale value marks a dead worker.
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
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
    # The number the model used to cite this source ([n]); NULL if never delivered with one.
    citation_number: Mapped[int | None] = mapped_column(Integer)
    # "own" | "competitor" | "third_party"
    domain_class: Mapped[str | None] = mapped_column(String(20))
    # The search query that first delivered this URL; NULL when it was only opened.
    retrieved_by: Mapped[str | None] = mapped_column(Text)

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
    """Fetched real page content.

    A row with an experiment_id is the one copy every run of that Experiment
    reads. A row without one is the project's latest copy, refreshed by chats.
    """

    __tablename__ = "snapshots"
    __table_args__ = (
        Index(
            "uq_snapshot_project_url", "project_id", "normalized_url", unique=True,
            postgresql_where=text("experiment_id IS NULL"),
        ),
        Index(
            "uq_snapshot_experiment_url", "experiment_id", "normalized_url", unique=True,
            postgresql_where=text("experiment_id IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    project_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("projects.id"), index=True)
    experiment_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("experiments.id"), index=True)

    url: Mapped[str] = mapped_column(Text)
    normalized_url: Mapped[str] = mapped_column(Text)   # scheme+host lowercased, no fragment/trailing slash
    title: Mapped[str] = mapped_column(Text, default="")
    text: Mapped[str] = mapped_column(Text, default="")
    content_hash: Mapped[str] = mapped_column(String(64), default="")
    fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# ─────────────────────────────────────────────────────────────────────────────
# Questions and Experiments
# ─────────────────────────────────────────────────────────────────────────────

class Question(Base):
    """A customer question the project wants to be the answer to.

    A Question a person typed is accepted from the start. One that Discover
    proposes is a candidate until a person accepts or rejects it; only accepted
    Questions are observed or used in Experiments.
    """

    __tablename__ = "questions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    project_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("projects.id"), index=True)
    text: Mapped[str] = mapped_column(Text)
    # How it was found: "manual" (typed), "seeded" (from the site), "generated" (from a Need),
    # "mined" (a search an engine ran; only rows from earlier versions have it).
    origin: Mapped[str] = mapped_column(String(20), default="manual")
    # "candidate" | "accepted" | "rejected"
    status: Mapped[str] = mapped_column(String(20), default="accepted")
    tags: Mapped[list] = mapped_column(JSONB, default=list, server_default=EMPTY_LIST)
    # The customer need it expresses, and how it came to it: "generated" (written for the
    # need), "assigned" (by a person) or "suggested" (a model proposed it and a person
    # accepted it). A mined Question with no need of its own takes its parent's when the
    # graph is built. With no need, the basis says why: "none" (a person said it expresses
    # none), "no_fit" (a model found none that fits), or null (nobody has looked).
    need_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("needs.id"), index=True)
    need_basis: Mapped[str | None] = mapped_column(String(20))
    # A need a model proposed and no person has accepted yet. It builds no Pathway.
    suggested_need_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("needs.id"))
    # For a mined Question: the Question that was being answered when the engine ran the search.
    parent_question_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("questions.id"))
    # "direct" (names the brand) | "adjacent" (names an Offering's category, not the brand) |
    # "indirect" (names neither). Null while the project has no Offering terms to tell them apart.
    directness: Mapped[str | None] = mapped_column(String(20))
    # Used to recognise the same question in other words. Null until Discover first needs it.
    embedding: Mapped[list[float] | None] = mapped_column(Vector(384))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Offering(Base):
    """Something the business sells or provides. Needs are derived from Offerings, and the
    Offering's terms are the words that make a Question "adjacent" rather than "indirect"."""

    __tablename__ = "offerings"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    project_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("projects.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    summary: Mapped[str] = mapped_column(Text, default="")
    # Names for the product category, e.g. ["bread flour", "flour"].
    terms: Mapped[list] = mapped_column(JSONB, default=list, server_default=EMPTY_LIST)
    page_urls: Mapped[list] = mapped_column(JSONB, default=list, server_default=EMPTY_LIST)
    origin: Mapped[str] = mapped_column(String(20), default="manual")     # "manual" | "suggested"
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Need(Base):
    """A customer problem or goal that an Offering could answer, stated without naming it."""

    __tablename__ = "needs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    project_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("projects.id"), index=True)
    offering_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("offerings.id"), index=True)
    text: Mapped[str] = mapped_column(Text)
    origin: Mapped[str] = mapped_column(String(20), default="generated")  # "generated" | "manual"
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class NeedOffering(Base):
    """An Offering that could answer a Need. Written when a Need is derived from an Offering
    ("generated") or when a person says so ("manual"). One Need can lead to several Offerings."""

    __tablename__ = "need_offerings"
    __table_args__ = (UniqueConstraint("need_id", "offering_id", name="uq_need_offering"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    need_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("needs.id"), index=True)
    offering_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("offerings.id"), index=True)
    origin: Mapped[str] = mapped_column(String(20), default="generated")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class GraphEdge(Base):
    """One edge of a project's Bridge graph. The whole graph is rebuilt from stored
    Observations, so a row's id does not outlive a rebuild.

    Nodes are named by kind and key: a need, an offering and a question by id, a query by
    its normalised text, a source by its normalised URL. Edges between question, query and
    source carry the engine target, how many Observations showed the edge, and the latest
    of them. Edges on the need side carry how they came about (`basis`) instead.
    """

    __tablename__ = "graph_edges"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    project_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("projects.id"), index=True)
    # need_offering | need_question | question_query | query_source | answer_source
    kind: Mapped[str] = mapped_column(String(20))
    from_kind: Mapped[str] = mapped_column(String(12))
    from_key: Mapped[str] = mapped_column(Text)
    to_kind: Mapped[str] = mapped_column(String(12))
    to_key: Mapped[str] = mapped_column(Text)
    question_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("questions.id"), index=True)
    engine_target: Mapped[str | None] = mapped_column(String(60))
    simulated: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    runs: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    run_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("runs.id"))
    similarity: Mapped[float | None] = mapped_column(Float)
    basis: Mapped[str | None] = mapped_column(String(20))       # generated | manual | assigned | inherited
    detail: Mapped[dict | None] = mapped_column(JSONB)          # a source's title, snippet and owner class
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Pathway(Base):
    """A Need the project could answer through an Offering, shown by at least one Question
    whose live answers do not cite the project on some engine. Kept across rebuilds by
    (need, offering); `active` is false once the evidence no longer supports it."""

    __tablename__ = "pathways"
    __table_args__ = (UniqueConstraint("need_id", "offering_id", name="uq_pathway_need_offering"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    project_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("projects.id"), index=True)
    need_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("needs.id"), index=True)
    offering_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("offerings.id"), index=True)
    gap_type: Mapped[str] = mapped_column(String(24))           # no_page | not_retrieved | retrieved_not_cited
    relevance: Mapped[float] = mapped_column(Float, default=0.0)
    openness: Mapped[float | None] = mapped_column(Float)       # empty while the project has no competitors
    reach: Mapped[int] = mapped_column(Integer, default=0)
    score: Mapped[float] = mapped_column(Float, default=0.0)
    status: Mapped[str] = mapped_column(String(20), default="open")     # open | dismissed
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    detail: Mapped[dict] = mapped_column(JSONB, default=dict)
    world_ids: Mapped[list] = mapped_column(JSONB, default=list, server_default=EMPTY_LIST)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Experiment(Base):
    """The same Questions run N times in a baseline and a treatment world."""

    __tablename__ = "experiments"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    project_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("projects.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    hypothesis: Mapped[str] = mapped_column(Text, default="")
    # "draft" | "running" | "finished" | "stopped"
    status: Mapped[str] = mapped_column(String(20), default="draft")
    stop_reason: Mapped[str | None] = mapped_column(Text)
    baseline_world_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("worlds.id"))
    treatment_world_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("worlds.id"))
    question_ids: Mapped[list] = mapped_column(JSONB, default=list)
    # Pages the result is narrowed to; empty means every page on the project's domains.
    target_pages: Mapped[list] = mapped_column(JSONB, default=list, server_default=EMPTY_LIST)
    pathway_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("pathways.id"), index=True)
    n: Mapped[int] = mapped_column(Integer, default=5)
    model: Mapped[str] = mapped_column(String(80))
    effort: Mapped[str] = mapped_column(String(20), default="default")
    # Ids of the rules live in each world when the Experiment started:
    # {"baseline": {"injections": [...], "overrides": [...], "page_patches": [...], "mock_pages": [...]}, "treatment": {...}}
    rule_ids: Mapped[dict | None] = mapped_column(JSONB)
    result: Mapped[dict | None] = mapped_column(JSONB)
    # Verdict on visibility share: "supported" | "inconclusive" | "not_supported" | "no_verdict"
    verdict: Mapped[str | None] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ExperimentSearchPin(Base):
    """Raw search results every run of an Experiment reads for one query."""

    __tablename__ = "experiment_search_pins"
    __table_args__ = (UniqueConstraint("experiment_id", "query", name="uq_experiment_search_pin"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    experiment_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("experiments.id"), index=True)
    query: Mapped[str] = mapped_column(Text)        # normalised: lower case, whitespace collapsed
    results: Mapped[list] = mapped_column(JSONB, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RunCitation(Base):
    """One citation marker in a run's answer."""

    __tablename__ = "run_citations"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    run_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("runs.id"), index=True)
    citation_number: Mapped[int] = mapped_column(Integer)
    sentence_index: Mapped[int] = mapped_column(Integer)
    url: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PagePatchOutput(Base):
    """The text a page patch produced for one version of a page.

    Keyed by patch and source content, so the same patch applied to the same
    text is computed once and every run reads the stored result.
    """

    __tablename__ = "page_patch_outputs"
    __table_args__ = (UniqueConstraint("patch_id", "content_hash", name="uq_page_patch_output"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    patch_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("page_patches.id"), index=True)
    content_hash: Mapped[str] = mapped_column(String(64))
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# ─────────────────────────────────────────────────────────────────────────────
# Observe
# ─────────────────────────────────────────────────────────────────────────────

class Competitor(Base):
    """Another brand the project is compared with in answers and citations."""

    __tablename__ = "competitors"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    project_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("projects.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    aliases: Mapped[list] = mapped_column(JSONB, default=list, server_default=EMPTY_LIST)
    domains: Mapped[list] = mapped_column(JSONB, default=list, server_default=EMPTY_LIST)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SiteLabel(Base):
    """Whether the project could get a mention on a third-party site: by posting there itself,
    by asking the owner, or not at all. One row per project and host. A label a person set is
    never replaced by a model's."""

    __tablename__ = "site_labels"
    __table_args__ = (UniqueConstraint("project_id", "host", name="uq_site_label_host"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    project_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("projects.id"), index=True)
    host: Mapped[str] = mapped_column(String(255))
    reach: Mapped[str] = mapped_column(String(12))                      # post | ask | no
    source: Mapped[str] = mapped_column(String(12), default="model")    # model | manual
    reason: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class RunRawOutput(Base):
    """A provider's response exactly as received, for one observation run.

    Never modified. Everything GeoRilla shows about the run is derived from it,
    and `extractor_version` says which parser version derived what is stored.
    """

    __tablename__ = "run_raw_outputs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    run_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("runs.id"), unique=True)
    target: Mapped[str] = mapped_column(String(60))
    raw: Mapped[dict] = mapped_column(JSONB)
    extractor_version: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RunQuery(Base):
    """One search query a run issued, in order."""

    __tablename__ = "run_queries"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    run_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("runs.id"), index=True)
    position: Mapped[int] = mapped_column(Integer)
    query: Mapped[str] = mapped_column(Text)
    # No longer written. Earlier versions recorded here the candidate made from the search.
    question_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("questions.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RunMention(Base):
    """A brand named in a run's answer: the project itself or a competitor."""

    __tablename__ = "run_mentions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    run_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("runs.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))       # "brand" | "competitor"
    name: Mapped[str] = mapped_column(Text)
    competitor_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("competitors.id"))
    # 1 = named first among all brands in the answer
    position: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# ─────────────────────────────────────────────────────────────────────────────
# Validate
# ─────────────────────────────────────────────────────────────────────────────

class ShippedChange(Base):
    """What a person says they published for an Experiment, and when.

    Append-only: the database refuses to change or delete a row. A correction is a new
    row, and taking a record back is a row of kind "withdrawn". The newest row for an
    Experiment is the one in force.
    """

    __tablename__ = "shipped_changes"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    project_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("projects.id"), index=True)
    experiment_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("experiments.id"), index=True)
    kind: Mapped[str] = mapped_column(String(12), default="shipped")       # "shipped" | "withdrawn"
    url: Mapped[str | None] = mapped_column(Text)
    applied_on: Mapped[date | None] = mapped_column(Date)
    note: Mapped[str] = mapped_column(Text, default="", server_default="")
    created_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Outcome(Base):
    """The grade of one Experiment on one engine target at one checkpoint.

    `track` names the reference date the checkpoint is counted from: "completion" (the day
    the Experiment finished) or "shipped:<id>" (the date of that shipped change). Recording
    or correcting a shipped change starts a new track; grades of an earlier track stay.
    Append-only, like shipped changes.
    """

    __tablename__ = "outcomes"
    __table_args__ = (
        UniqueConstraint("experiment_id", "engine_target", "checkpoint_days", "track", name="uq_outcome_checkpoint"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    project_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("projects.id"), index=True)
    experiment_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("experiments.id"), index=True)
    engine_target: Mapped[str] = mapped_column(String(60))
    checkpoint_days: Mapped[int] = mapped_column(Integer)                   # 7 | 14 | 28
    track: Mapped[str] = mapped_column(String(60))
    shipped_change_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("shipped_changes.id"))
    reference_date: Mapped[date] = mapped_column(Date)
    metric: Mapped[str] = mapped_column(String(20))                         # visibility_share | citation_rate
    # Whether the Experiment itself found this metric supported, so the grade tests a prediction.
    predicted: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    grade: Mapped[str] = mapped_column(String(24))     # verified | resolved_unattributed | unchanged | unobservable
    reason: Mapped[str | None] = mapped_column(String(40))                  # why it is unobservable
    direction: Mapped[str | None] = mapped_column(String(8))                # up | down | flat
    before_rate: Mapped[float | None] = mapped_column(Float)
    after_rate: Mapped[float | None] = mapped_column(Float)
    difference: Mapped[float | None] = mapped_column(Float)
    low: Mapped[float | None] = mapped_column(Float)
    high: Mapped[float | None] = mapped_column(Float)
    before_runs: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    after_runs: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    # Windows, days with answers, answers per Question, the search setting and any narrowing to pages.
    detail: Mapped[dict | None] = mapped_column(JSONB)
    graded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ShareLink(Base):
    """A read-only link to one Experiment result or to the Outcomes summary, for someone
    without an account. Only a digest of the token is stored, so a link is shown once."""

    __tablename__ = "share_links"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    project_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("projects.id"), index=True)
    kind: Mapped[str] = mapped_column(String(12))                           # "experiment" | "outcomes"
    experiment_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("experiments.id"))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    opened_count: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    last_opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
