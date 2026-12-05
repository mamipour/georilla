from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/georilla"
    secret_key: str = "change-me"
    session_cookie_secure: bool = True
    allowed_origin: str = "http://127.0.0.1:5174"

    # ── Model providers ──────────────────────────────────────────────────────
    openai_api_key: str = ""
    # Live web-search provider used to seed WorldSearchCache on a cache miss.
    search_api_key: str = ""

    # Advertised to the frontend via GET /capabilities. Comma-separated in .env:
    #   MODELS=gpt-4o,gpt-4o-mini
    models: list[str] = ["chat-latest", "gpt-6-astra", "gpt-6.1-sol", "gpt-6-luna"]
    efforts: list[str] = ["default", "none", "low", "medium", "high", "xhigh", "max"]
    modes: list[str] = ["instrumented", "native"]

    # ── Embeddings ───────────────────────────────────────────────────────────
    # Local sentence-transformer for QueryInjection topic matching.
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_model_dir: str = "./models/all-MiniLM-L6-v2"
    embedding_threshold: float = 0.40   # cosine similarity cutoff for an injection to fire
    # Load the model at startup so the first POST /injections is not a multi-second request.
    embedding_warm_on_startup: bool = True


settings = Settings()
