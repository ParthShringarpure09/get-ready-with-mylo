"""Environment-based application settings."""

from functools import lru_cache
from typing import Literal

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
    openai_vision_model: str = "gpt-5.6"
    # Longest side sent to the vision model; smaller = cheaper and faster.
    analysis_max_side: int = 2048
    # Clean product images for confirmed garments (Phase 3b).
    reconstruction_enabled: bool = True
    openai_image_model: str = "gpt-image-2"
    reconstruction_size: str = "1024x1536"
    reconstruction_quality: str = "high"
    reconstructions_per_user_per_day: int = 30

    # --- Background jobs ------------------------------------------------
    job_max_attempts: int = 3
    job_retry_base_seconds: int = 30
    job_stale_after_seconds: int = 10 * 60
    worker_poll_seconds: float = 2.0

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
