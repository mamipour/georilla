from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_SECRETS = frozenset({"change-me", "change-me-in-production", ""})


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # "development" and "test" accept default secrets; anything else refuses them.
    environment: str = "development"

    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/georilla"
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

    def check(self) -> None:
        """Refuse to start on default secrets outside development and test."""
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
