"""Environment-based application settings."""

from functools import lru_cache
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application configuration, loaded from environment variables and `.env`.

    All variables are namespaced with the `MYLO_` prefix to avoid collisions
    with unrelated environment variables on the host.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="MYLO_",
        extra="ignore",
    )

    environment: Literal["development", "testing", "production"] = "development"

    postgres_host: str = "localhost"
    postgres_port: int = 5433
    postgres_db: str = "mylo_db"

    postgres_app_user: str = "mylo_app"
    postgres_app_password: str

    # Only required when running Alembic migrations locally.
    postgres_migrator_user: str = "mylo_migrator"
    postgres_migrator_password: str | None = None

    sqlalchemy_echo: bool = False
    # Connections per API/worker process (SQLAlchemy pool). Keep
    # (processes x (pool_size + max_overflow)) under Postgres max_connections.
    db_pool_size: int = 5
    db_max_overflow: int = 5
    db_pool_timeout_seconds: int = 10

    # --- Operations -------------------------------------------------------
    log_level: str = "INFO"
    # JSON lines (one object per log record) for log collectors. Defaults to
    # on in production, off elsewhere.
    log_json: bool | None = None
    # Interactive API docs (/docs, /redoc, /openapi.json). Defaults to off in
    # production, on elsewhere.
    expose_docs: bool | None = None

    # --- Authentication / sessions -------------------------------------
    # Server-side sessions: the cookie holds a random token; the database
    # stores only its SHA-256 hash (see models/session.py).
    session_cookie_name: str = "mylo_session"
    csrf_cookie_name: str = "mylo_csrf"
    csrf_header_name: str = "X-CSRF-Token"
    session_ttl_days: int = 14
    # `Secure` cookies are only sent over HTTPS. Browsers treat
    # http://localhost as a secure context, so this can stay True locally.
    cookie_secure: bool = True

    # How many proxies in front of the app APPEND the client address to
    # X-Forwarded-For (a cloud load balancer, Cloudflare). The client IP is
    # the entry that many places from the right; anything further left was
    # written by the client and is ignored. 0 = use the TCP peer address.
    # Next.js passes the header through without appending, so it is not counted.
    trusted_proxy_hops: int = 0

    # Login throttling (in-process; see core/rate_limit.py for limits).
    login_max_attempts_per_email: int = 10
    login_max_attempts_per_ip: int = 50
    login_window_seconds: int = 15 * 60

    # --- Media storage --------------------------------------------------
    # Local private directory for development. Never served directly:
    # images are only returned through authorised API routes.
    storage_dir: str = "var/storage"
    # "local" (private directory, development) or "s3" (S3, Cloudflare R2 or MinIO).
    storage_backend: Literal["local", "s3"] = "local"
    s3_bucket: str | None = None
    s3_endpoint_url: str | None = None  # e.g. http://localhost:9000 for MinIO
    s3_region: str = "eu-west-2"
    s3_access_key_id: str | None = None  # falls back to the standard AWS_* variables
    s3_secret_access_key: str | None = None
    upload_max_bytes: int = 15 * 1024 * 1024
    upload_max_pixels: int = 40_000_000
    uploads_per_user_per_day: int = 20

    # --- Garment intelligence (OpenAI) ---------------------------------
    openai_api_key: str | None = None
    # Checked against the golden set (python -m mylo_api.evaluation) before
    # each change. Prices, Nov 2026: Terra $1/$5 per 1M tokens, roughly 1 cent
    # a photo; gpt-5.6 Sol was $5/$30.
    openai_vision_model: str = "gpt-6.1-terra"
    # Longest side sent to the vision model; smaller = cheaper and faster.
    analysis_max_side: int = 2048
    # Clean product images for confirmed garments (Phase 3b).
    reconstruction_enabled: bool = True
    # gpt-image-2.5 "high" uses the token budget gpt-image-2 spent at medium:
    # about $0.04 per 1024x1536 image instead of about $0.17. Sunburst is the
    # slower, higher-rated variant at the same price; images are made in the
    # background, so speed doesn't matter. Compare models on your own garments
    # with scripts/compare_image_models.py before changing this.
    openai_image_model: str = "gpt-image-2.5-sunburst"
    reconstruction_size: str = "1024x1536"
    reconstruction_quality: str = "high"
    reconstructions_per_user_per_day: int = 30

    # --- Wardrobe assistant (chat) -------------------------------------
    # Chat model: the cheapest tier is enough, as it only phrases answers from
    # tool results (GPT-6 Luna, $0.10/$0.50 per 1M tokens). Empty = use the
    # vision model.
    openai_chat_model: str | None = "gpt-6-luna"
    assistant_messages_per_user_per_day: int = 50

    # --- Homepage guide chat (about Mylo itself; no wardrobe access) ------
    # Empty = the chat model. Answers come from a fixed knowledge file sent
    # with each question (about 4-5k tokens in "For employers" mode).
    openai_guide_model: str | None = None
    guide_messages_per_user_per_day: int = 40

    # --- Personal Stylist ---------------------------------------------------
    # Structured steps (understand, plan, style) and Mylo's replies. Empty =
    # the chat model. Cheaper tiers on purpose: a look is about 4 calls.
    openai_stylist_model: str | None = None
    openai_stylist_reply_model: str | None = None
    stylist_turns_per_user_per_day: int = 60
    # Relative times ("tonight at 9") are read in this zone unless the place
    # found says otherwise.
    stylist_timezone: str = "Europe/London"
    # OpenStreetMap's usage policy asks for an identifying User-Agent.
    osm_user_agent: str = (
        "GetReadyWithMylo/1.0 (+https://github.com/ParthShringarpure09/get-ready-with-mylo)"
    )
    # A styling turn is one job; it is never retried automatically (it has
    # already spoken to the user), so the worker polls it quickly.
    stylist_lookups_enabled: bool = True

    # --- Receipts (add garments from a receipt photo) --------------------
    # Empty = the vision model. Receipts are mostly text, so a cheap tier works.
    openai_receipt_model: str | None = None
    receipts_per_user_per_day: int = 20

    # --- AI spending cap ------------------------------------------------
    # Ceiling on estimated OpenAI spend across ALL users per calendar month
    # (UTC). Each paid call is recorded in `ai_usage_events` before it is
    # made; once the month's total would pass the cap, new uploads and image
    # requests are refused and queued jobs wait until there is budget again.
    # 0 pauses all paid AI calls.
    ai_monthly_budget_usd: float = 50.0
    # Conservative per-call estimates (USD). Check them against OpenAI's
    # current prices and the token counts recorded in processing_jobs.result.
    ai_cost_photo_analysis_usd: float = 0.02
    ai_cost_reconstruction_usd: float = 0.08
    ai_cost_text_embedding_usd: float = 0.0001
    ai_cost_assistant_message_usd: float = 0.003
    ai_cost_receipt_reading_usd: float = 0.02
    ai_cost_guide_message_usd: float = 0.005
    ai_cost_styling_turn_usd: float = 0.015
    # How long a job waits before re-checking the budget.
    ai_budget_retry_seconds: int = 3600

    # --- Background jobs ------------------------------------------------
    job_max_attempts: int = 3
    job_retry_base_seconds: int = 30
    job_stale_after_seconds: int = 10 * 60
    worker_poll_seconds: float = 2.0

    @model_validator(mode="after")
    def _production_guards(self) -> "Settings":
        if self.environment == "production":
            if not self.cookie_secure:
                raise ValueError("MYLO_COOKIE_SECURE must be true in production.")
            if self.expose_docs:
                raise ValueError("MYLO_EXPOSE_DOCS must not be enabled in production.")
        return self

    @property
    def docs_enabled(self) -> bool:
        if self.expose_docs is not None:
            return self.expose_docs
        return self.environment != "production"

    @property
    def json_logs(self) -> bool:
        if self.log_json is not None:
            return self.log_json
        return self.environment == "production"

    @property
    def database_url(self) -> str:
        """Connection URL for the application role (read/write, no DDL)."""
        return (
            f"postgresql+psycopg://{self.postgres_app_user}:{self.postgres_app_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @property
    def migrator_database_url(self) -> str:
        """Connection URL for the migrator role, used by Alembic."""
        if not self.postgres_migrator_password:
            raise ValueError("MYLO_POSTGRES_MIGRATOR_PASSWORD must be set to run migrations.")
        return (
            f"postgresql+psycopg://{self.postgres_migrator_user}:{self.postgres_migrator_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )


@lru_cache
def get_settings() -> Settings:
    """Return a cached, validated Settings instance."""
    return Settings()  # type: ignore[call-arg]
