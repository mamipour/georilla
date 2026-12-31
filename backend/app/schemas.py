"""Pydantic schemas — request bodies (In) and response shapes (Out)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

# ─────────────────────────────────────────────────────────────────────────────
# Auth
# ─────────────────────────────────────────────────────────────────────────────

class LoginIn(BaseModel):
    username: str
    password: str

class PasswordIn(BaseModel):
    current_password: str
    new_password: str

class UserOut(BaseModel):
    id: uuid.UUID
    username: str
    created_at: datetime

class LoginOut(UserOut):
    """Login response — extends UserOut with a CSRF token for state-changing requests."""
    csrf_token: str

class MeOut(UserOut):
    """GET /auth/me — includes the CSRF token so the frontend can restore it after a page reload."""
    csrf_token: str


# ─────────────────────────────────────────────────────────────────────────────
# Projects
# ─────────────────────────────────────────────────────────────────────────────

class ProjectIn(BaseModel):
    name: str
    website_url: str
    description: str = ""
    aliases: list[str] = []           # other names the brand goes by
    extra_domains: list[str] = []     # domains besides website_url that count as the project

class ProjectPatch(BaseModel):
    name: str | None = None
    website_url: str | None = None
    description: str | None = None
    aliases: list[str] | None = None
    extra_domains: list[str] | None = None
    engine_targets: list[str] | None = None     # empty = every configured engine target
    observe_k: int | None = None                # runs per question, per target, per batch
    schedule_enabled: bool | None = None        # the daily observation batch
    daily_run_cap: int | None = None            # observation runs the project may queue per day
    observe_force_search: bool | None = None    # make every observation search the web
    archived: bool | None = None    # false restores an archived project

class ProjectOut(BaseModel):
    id: uuid.UUID
    name: str
    website_url: str
    description: str
    aliases: list[str] = []
    extra_domains: list[str] = []
    engine_targets: list[str] = []
    observe_k: int = 5
    schedule_enabled: bool = False
    daily_run_cap: int = 200
    observe_force_search: bool = False
    next_observation_at: datetime | None = None
    archived_at: datetime | None
    created_at: datetime


# ─────────────────────────────────────────────────────────────────────────────
# Worlds
# ─────────────────────────────────────────────────────────────────────────────

class WorldIn(BaseModel):
    name: str = ""      # blank gets "World N"

class WorldCopyIn(BaseModel):
    name: str = ""

class WorldPatch(BaseModel):
    name: str | None = None

class WorldOut(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    name: str
    is_default: bool = False
    archived_at: datetime | None
    created_at: datetime


class ChangeOut(BaseModel):
    """A world other than the default, described as the change it holds."""
    id: uuid.UUID
    name: str
    archived_at: datetime | None
    created_at: datetime
    counts: dict[str, int]          # live rules by kind: injections, overrides, page_patches, mock_pages
    experiments: list[dict]         # [{id, name, status}] that use it as the treatment
    pathway: dict | None            # {id, need} when it was opened from a pathway
    conversations: int              # Explore conversations asked in it


# ─────────────────────────────────────────────────────────────────────────────
# QueryInjection
# ─────────────────────────────────────────────────────────────────────────────

class QueryInjectionIn(BaseModel):
    topic: str
    url: str
    title: str = ""
    snippet: str = ""
    position: int = 1

class QueryInjectionPatch(BaseModel):
    topic: str | None = None
    url: str | None = None
    title: str | None = None
    snippet: str | None = None
    position: int | None = None

class QueryInjectionOut(BaseModel):
    id: uuid.UUID
    world_id: uuid.UUID
    topic: str
    url: str
    title: str
    snippet: str
    position: int
    question_id: uuid.UUID | None = None    # the Question whose runs it applies to; none means any
    on_both_sides: bool = False             # in the results today too, so an Experiment shows it on both sides
    replaces_id: uuid.UUID | None
    retired_at: datetime | None
    created_at: datetime


# ─────────────────────────────────────────────────────────────────────────────
# ListingOverride
# ─────────────────────────────────────────────────────────────────────────────

class ListingOverrideIn(BaseModel):
    url: str
    title: str = ""
    snippet: str = ""

class ListingOverridePatch(BaseModel):
    title: str | None = None
    snippet: str | None = None

class ListingOverrideOut(BaseModel):
    id: uuid.UUID
    world_id: uuid.UUID
    url: str
    title: str
    snippet: str
    replaces_id: uuid.UUID | None
    retired_at: datetime | None
    created_at: datetime


# ─────────────────────────────────────────────────────────────────────────────
# PagePatch
# ─────────────────────────────────────────────────────────────────────────────

class PagePatchIn(BaseModel):
    url: str
    prompt: str

class PagePatchPatch(BaseModel):
    prompt: str | None = None

class PagePatchOut(BaseModel):
    id: uuid.UUID
    world_id: uuid.UUID
    url: str
    prompt: str
    replaces_id: uuid.UUID | None
    retired_at: datetime | None
    created_at: datetime


# ─────────────────────────────────────────────────────────────────────────────
# MockPage
# ─────────────────────────────────────────────────────────────────────────────

class MockPageIn(BaseModel):
    url: str
    title: str = ""
    content: str

class MockPagePatch(BaseModel):
    title: str | None = None
    content: str | None = None

class MockPageOut(BaseModel):
    id: uuid.UUID
    world_id: uuid.UUID
    url: str
    title: str
    content: str
    replaces_id: uuid.UUID | None
    retired_at: datetime | None
    created_at: datetime


# ─────────────────────────────────────────────────────────────────────────────
# WorldSearchCache
# ─────────────────────────────────────────────────────────────────────────────

class SearchResultRow(BaseModel):
    url: str
    title: str
    snippet: str

class CacheEntryIn(BaseModel):
    """Manual seed — bypasses the live search API."""
    query: str
    results: list[SearchResultRow]

class CacheEntryOut(BaseModel):
    id: uuid.UUID
    world_id: uuid.UUID
    query: str
    results: list[dict]
    source: str   # "live" | "manual"
    created_at: datetime


# ─────────────────────────────────────────────────────────────────────────────
# WorldEffect
# ─────────────────────────────────────────────────────────────────────────────

class EffectOut(BaseModel):
    id: uuid.UUID
    run_id: uuid.UUID
    kind: str
    rule_id: uuid.UUID
    query: str
    url: str
    similarity: float | None
    position: int | None
    created_at: datetime


# ─────────────────────────────────────────────────────────────────────────────
# Conversations
# ─────────────────────────────────────────────────────────────────────────────

class ConversationIn(BaseModel):
    world_id: uuid.UUID
    title: str = "New conversation"
    model: str
    effort: str = "default"

class ConversationPatch(BaseModel):
    title: str | None = None
    model: str | None = None
    effort: str | None = None

class ConversationOut(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    world_id: uuid.UUID
    parent_conversation_id: uuid.UUID | None
    branch_message_id: uuid.UUID | None = None
    kind: str = "explore"                   # "system" = belongs to one Experiment run; read-only
    experiment_id: uuid.UUID | None = None  # set for an experiment run's conversation
    question_id: uuid.UUID | None = None    # set for an experiment or observation run's conversation
    engine_target: str | None = None        # set for an observation: the real engine that answered
    title: str
    model: str
    effort: str
    archived_at: datetime | None
    created_at: datetime
    # Populated when listing conversations so the UI can show the working indicator.
    latest_run_id: uuid.UUID | None = None
    run_status: str | None = None


# ─────────────────────────────────────────────────────────────────────────────
# Messages
# ─────────────────────────────────────────────────────────────────────────────

class MessageOut(BaseModel):
    id: uuid.UUID
    conversation_id: uuid.UUID
    run_id: uuid.UUID | None
    ordinal: int
    role: str           # "user" | "assistant"
    content: str
    # Derived from the linked Run: "pending" while running, terminal status or "complete" when done.
    status: str
    created_at: datetime

class MessageIn(BaseModel):
    """Body for POST /conversations/{id}/messages (send Idempotency-Key header to retry safely)."""
    content: str
    # current message count; guards against stale-tab submit. Optional — defaults to 0
    # so callers that don't track it still work (idempotency-key is the primary safety net).
    revision: int = 0
    # Only client-originated roles are accepted; "assistant" rows are written by the runner.
    origin: Literal["user", "system"] = "user"

class BranchIn(BaseModel):
    """Fork the conversation at a given message and start a new thread.

    Run mode is chosen per run (RunIn.mode), not per conversation.
    """
    message_id: uuid.UUID
    title: str | None = None
    model: str | None = None
    effort: str | None = None


# ─────────────────────────────────────────────────────────────────────────────
# Runs
# ─────────────────────────────────────────────────────────────────────────────

class RunIn(BaseModel):
    question: str
    model: str | None = None        # overrides conversation.model when set
    mode: str | None = None         # "instrumented" | "native"
    engine_target: str | None = None  # for "native": which real engine; default the first configured
    objective: dict | None = None   # see checks.normalize_objective for shape
    baseline_run_id: uuid.UUID | None = None

class RunOut(BaseModel):
    id: uuid.UUID
    conversation_id: uuid.UUID
    status: str
    mode: str
    config: dict
    objective: dict | None
    baseline_run_id: uuid.UUID | None
    usage: dict | None
    cost: float | None = None
    metrics: dict | None = None
    sources: list[dict] | None = None   # citation registry: [{id, url, title}]
    experiment_id: uuid.UUID | None = None
    question_id: uuid.UUID | None = None
    condition: str | None = None
    engine_target: str | None = None
    error_category: str | None
    last_sequence: int              # highest RunEvent.sequence seen (0 if none)
    created_at: datetime


# ─────────────────────────────────────────────────────────────────────────────
# RunReview
# ─────────────────────────────────────────────────────────────────────────────

class RunReviewOut(BaseModel):
    id: uuid.UUID
    run_id: uuid.UUID
    version: int
    status: str
    checks: dict        # full output of checks.evaluate()
    created_at: datetime


# ─────────────────────────────────────────────────────────────────────────────
# Questions and Experiments
# ─────────────────────────────────────────────────────────────────────────────

class QuestionIn(BaseModel):
    text: str
    tags: list[str] = []
    need_id: uuid.UUID | None = None    # the Need the person says it expresses, when they say


class NeedClosestIn(BaseModel):
    text: str


class NeedAcceptIn(BaseModel):
    question_ids: list[uuid.UUID] | None = None     # None accepts every proposed Need

class QuestionPatch(BaseModel):
    text: str | None = None
    tags: list[str] | None = None
    need_id: uuid.UUID | None = None    # sent as null to say the Question expresses no Need

class NeedIn(BaseModel):
    text: str
    offering_id: uuid.UUID

class PathwayPatch(BaseModel):
    status: Literal["open", "dismissed"]

class PathwayRewriteIn(BaseModel):
    world_id: uuid.UUID     # a world that was opened from this Pathway

class PathwaySimulateIn(BaseModel):
    # Test a different gap than the one the evidence names; empty keeps the Pathway's own.
    intervention: Literal["no_page", "not_retrieved", "retrieved_not_cited", "mention"] | None = None
    url: str | None = None      # with "mention": the third-party page to get a mention on

class QuestionRef(BaseModel):
    id: uuid.UUID
    text: str

class NeedRef(BaseModel):
    id: uuid.UUID
    text: str
    offering_id: uuid.UUID | None = None

class QuestionOut(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    text: str
    origin: str                         # manual | seeded | generated | mined
    status: str                         # candidate | accepted | rejected
    tags: list[str]
    directness: str | None = None       # direct | adjacent | indirect; null without Offering terms
    need: NeedRef | None = None
    suggested_need: NeedRef | None = None   # a Need a model proposed, not yet accepted
    parent: QuestionRef | None = None   # for a mined Question: the Question that was being answered
    reviewed_at: datetime | None = None
    created_at: datetime

class ReviewIn(BaseModel):
    question_ids: list[uuid.UUID]
    decision: Literal["accept", "reject", "reopen"]

class OfferingIn(BaseModel):
    name: str
    summary: str = ""
    terms: list[str] = []
    page_urls: list[str] = []

class OfferingPatch(BaseModel):
    name: str | None = None
    summary: str | None = None
    terms: list[str] | None = None
    page_urls: list[str] | None = None

class OfferingOut(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    name: str
    summary: str
    terms: list[str]
    page_urls: list[str]
    origin: str
    created_at: datetime

class DiscoverStartIn(BaseModel):
    kind: Literal["discover_offerings", "discover_questions"]

class ExperimentIn(BaseModel):
    name: str
    hypothesis: str = ""
    baseline_world_id: uuid.UUID
    treatment_world_id: uuid.UUID
    question_ids: list[uuid.UUID]
    target_pages: list[str] = []
    pathway_id: uuid.UUID | None = None     # the Pathway this Experiment tests, if it came from one
    n: int = 5
    model: str
    effort: str = "default"

class ExperimentPatch(BaseModel):
    name: str | None = None
    hypothesis: str | None = None
    baseline_world_id: uuid.UUID | None = None
    treatment_world_id: uuid.UUID | None = None
    question_ids: list[uuid.UUID] | None = None
    target_pages: list[str] | None = None
    n: int | None = None
    model: str | None = None
    effort: str | None = None

class ExperimentStopIn(BaseModel):
    reason: str = ""

class ExperimentOut(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    name: str
    hypothesis: str
    status: str                 # draft | running | finished | stopped
    stop_reason: str | None
    baseline_world_id: uuid.UUID
    treatment_world_id: uuid.UUID
    question_ids: list[uuid.UUID]
    target_pages: list[str]
    pathway_id: uuid.UUID | None = None
    n: int
    model: str
    effort: str
    verdict: str | None         # verdict on the figure named by `judged_on`
    # visibility_share, or mention_rate when the change touches only other sites' pages
    judged_on: str = "visibility_share"
    # Pages the change shows on both sides, as they read today.
    pages_on_both_sides: int = 0
    # Rules the treatment adds, by kind: recorded at the start, live while it is a draft.
    change: dict[str, int] = {}
    progress: dict              # {total, completed, active, not_completed, expected}
    result: dict | None = None  # only on GET /experiments/{id}
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


# ─────────────────────────────────────────────────────────────────────────────
# Observe
# ─────────────────────────────────────────────────────────────────────────────

class CompetitorIn(BaseModel):
    name: str
    aliases: list[str] = []
    domains: list[str] = []

class CompetitorPatch(BaseModel):
    name: str | None = None
    aliases: list[str] | None = None
    domains: list[str] | None = None

class CompetitorOut(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    name: str
    aliases: list[str]
    domains: list[str]
    created_at: datetime

class ObserveIn(BaseModel):
    targets: list[str] | None = None    # default: the project's engine targets
    k: int | None = None                # default: the project's observe_k


# ─────────────────────────────────────────────────────────────────────────────
# Validate
# ─────────────────────────────────────────────────────────────────────────────

class ShippedChangeIn(BaseModel):
    url: str
    applied_on: date
    note: str = ""


class WithdrawIn(BaseModel):
    note: str = ""


class ShareLinkIn(BaseModel):
    kind: str                               # "experiment" | "outcomes"
    experiment_id: uuid.UUID | None = None
    days: int | None = None                 # default: SHARE_LINK_DEFAULT_DAYS


# ─────────────────────────────────────────────────────────────────────────────
# Jobs
# ─────────────────────────────────────────────────────────────────────────────

class JobOut(BaseModel):
    id: uuid.UUID
    kind: str
    status: str         # queued | running | done | failed
    result: dict | None
    error: str | None
    created_at: datetime


# ─────────────────────────────────────────────────────────────────────────────
# Capabilities
# ─────────────────────────────────────────────────────────────────────────────

class CapabilitiesOut(BaseModel):
    openai_configured: bool
    search_configured: bool
    modes: list[str]
    models: list[str]
    efforts: list[str]


# ─────────────────────────────────────────────────────────────────────────────
# Common envelopes
# ─────────────────────────────────────────────────────────────────────────────

class Deleted(BaseModel):
    id: uuid.UUID
    deleted: bool = True


# ─────────────────────────────────────────────────────────────────────────────
# Goals and site labels
# ─────────────────────────────────────────────────────────────────────────────

class Listing(BaseModel):
    title: str = ""
    snippet: str = ""


class NewPage(BaseModel):
    title: str = ""
    content: str


class GoalIn(BaseModel):
    """Everything a change does to one page. Saving replaces what it did to that page before."""
    url: str
    listing: Listing = Listing()            # how the page reads in results with the change
    today: Listing = Listing()              # how it reads there today
    in_results: bool = False                # put it in the results for the Questions below
    both_sides: bool = False                # it is in the results today, so both sides of an Experiment show it
    question_ids: list[uuid.UUID] = []
    position: int = 1
    page_prompt: str = ""                   # an edit to the page's text, applied when the engine opens it
    new_page: NewPage | None = None         # the page does not exist: this is its text


class GoalRemoveIn(BaseModel):
    url: str


class PageListingIn(BaseModel):
    url: str
    # The Questions under test: whether the test's own search returns the page is asked for these.
    question_ids: list[uuid.UUID] = []


class SiteLabelIn(BaseModel):
    host: str
    reach: Literal["post", "ask", "no", "rival"] | None = None      # None goes back to the automatic label


class SiteSortIn(BaseModel):
    # Sort again the sites labelled before home pages were read, in place of the unsorted ones.
    recheck: bool = False


class SiteCompetitorsIn(BaseModel):
    hosts: list[str] = Field(min_length=1, max_length=2000)

