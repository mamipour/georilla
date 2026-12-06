from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_SECRETS = frozenset({"change-me", "change-me-in-production", ""})


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # "development" and "test" accept default secrets; anything else refuses them.
    environment: str = "development"

    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/georilla"

    # Fixture mode replaces the model, the search provider and the embedding
    # model with deterministic scripts, for end-to-end tests and demos without
    # keys. Its data is not real, so it only runs on a database whose name ends
    # in _test or _demo, and never in production.
    fixture_mode: bool = False
    secret_key: str = "change-me"
    session_cookie_secure: bool = True
    allowed_origin: str = "http://127.0.0.1:5174"

    # ── Model providers ──────────────────────────────────────────────────────
    openai_api_key: str = ""
    # Live web-search provider used to seed WorldSearchCache on a cache miss.
    search_api_key: str = ""

    # Advertised to the frontend via GET /capabilities (JSON list syntax in .env).
    models: list[str] = ["chat-latest", "gpt-6-astra", "gpt-6.1-sol", "gpt-6-luna"]
    efforts: list[str] = ["default", "none", "low", "medium", "high", "xhigh", "max"]
    modes: list[str] = ["instrumented", "native"]

    # ── Observe: real AI engines ─────────────────────────────────────────────
    anthropic_api_key: str = ""
    perplexity_api_key: str = ""
    observe_openai_model: str = "chat-latest"
    observe_claude_model: str = "claude-opus-5-5"
    # Settles ambiguous brand-name matches in live answers; empty uses the first of `models`.
    mention_check_model: str = ""

    # ── Discover ─────────────────────────────────────────────────────────────
    # Writes Offerings, Needs and candidate Questions; empty uses the first of `models`.
    discover_model: str = ""
    # Two questions at least this alike (cosine of their embeddings) are one question.
    # Set from real engine searches: rewordings of one search scored 0.93 and above,
    # different questions on one topic 0.71 and below.
    discover_duplicate_similarity: float = 0.9
    # A search at least this like the Question it was issued for is that Question in other words,
    # not a new one. Two live Claude searches scored 0.89 and 0.93 against the question asked.
    # The other side is thinner: twenty searches written by hand to be on a different point of the
    # same topic scored 0.79 and below. No engine has yet issued such a search to measure.
    discover_rewording_similarity: float = 0.85
    discover_seed_questions: int = 12
    discover_max_offerings: int = 8             # Offerings whose needs one generation works out
    # A first live run with 4 needs of 3 questions for 8 offerings proposed 101 candidates: too many to review.
    discover_needs_per_offering: int = 3
    discover_questions_per_need: int = 2
    discover_site_text_limit: int = 8000        # characters of the home page given to the model

    # ── Bridge ───────────────────────────────────────────────────────────────
    # Observations older than this are not evidence of what engines do today.
    bridge_window_days: int = 30
    bridge_rewrite_text_limit: int = 12000      # characters of a page given to the model to rewrite

    # ── Validate ─────────────────────────────────────────────────────────────
    # A checkpoint is graded only when each window has answers on at least this many days,
    # and every Question has at least this many answers in each window. Below that the
    # grade is "unobservable": an interval drawn from one or two days says nothing.
    validate_min_days: int = 3
    validate_min_runs: int = 3
    # A checkpoint waits this long for answers that were queued inside its window, then is graded without them.
    validate_grace_hours: int = 6
    share_link_default_days: int = 30
    share_link_max_days: int = 365

    # "json" writes one JSON object per log line; anything else writes plain lines.
    log_format: str = "plain"
    log_level: str = "INFO"
    # Unhandled and logged errors go to Sentry when this is set.
    sentry_dsn: str = ""
    sentry_traces_sample_rate: float = 0.0
    observe_perplexity_effort: str = "low"      # a Perplexity Agent API preset
    observe_max_searches: int = 5
    observe_default_k: int = 5                  # runs per question, per engine target, per batch
    # Runs a project may queue per day. A count, not a currency amount, because
    # it must hold even when no price is configured and cost is unknown.
    observe_daily_run_cap: int = 200

    # Price per million tokens, per model: {"gpt-x": {"input": 1.25, "output": 10}}.
    # A model without an entry records its token usage and no cost.
    model_prices: dict[str, dict[str, float]] = {}

    # ── Runner ───────────────────────────────────────────────────────────────
    max_rounds: int = 8                 # tool rounds before "round budget reached"
    search_results_delivered: int = 10
    page_text_limit: int = 20_000       # characters of page text delivered to the model
    fetch_timeout_seconds: float = 15.0
    fetch_max_bytes: int = 2_000_000
    run_stale_seconds: int = 180        # a running run with no heartbeat for this long is interrupted

    # ── Experiments ──────────────────────────────────────────────────────────
    experiment_max_runs: int = 400

    # ── Embeddings ───────────────────────────────────────────────────────────
    # Local sentence-transformer for QueryInjection topic matching.
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_model_dir: str = "./models/all-MiniLM-L6-v2"
    embedding_threshold: float = 0.40   # cosine similarity cutoff for an injection to fire
    # Load the model at startup so the first POST /injections is not a multi-second request.
    embedding_warm_on_startup: bool = True

    def database_name(self) -> str:
        return self.database_url.rsplit("/", 1)[-1].split("?", 1)[0]

    def check(self) -> None:
        """Refuse to start on default secrets outside development and test, and
        refuse fixture mode anywhere its scripted data could mix with real data."""
        if self.fixture_mode:
            if self.environment not in ("development", "test"):
                raise RuntimeError("refusing to start: FIXTURE_MODE is not allowed outside development and test")
            if not self.database_name().endswith(("_test", "_demo")):
                raise RuntimeError(
                    "refusing to start: FIXTURE_MODE needs a database whose name ends in _test or _demo"
                )
        if self.environment in ("development", "test"):
            return
        problems = []
        if self.secret_key in DEFAULT_SECRETS:
            problems.append("SECRET_KEY is unset or a default value")
        if "postgres:postgres@" in self.database_url:
            problems.append("DATABASE_URL uses the default database password")
        if not self.session_cookie_secure:
            problems.append("SESSION_COOKIE_SECURE must be true")
        if problems:
            raise RuntimeError("refusing to start: " + "; ".join(problems))


settings = Settings()
