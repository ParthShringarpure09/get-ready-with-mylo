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
