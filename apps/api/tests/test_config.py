import pytest
from pydantic import ValidationError

from mylo_api.config import Settings, get_settings


def test_settings_loads_from_environment() -> None:
    settings = get_settings()

    assert settings.environment == "testing"
    assert settings.postgres_db == "mylo_db"
    assert settings.postgres_app_user == "mylo_app"
    assert settings.postgres_app_password


def test_database_url_uses_app_role() -> None:
    settings = get_settings()

    url = settings.database_url
    assert url.startswith("postgresql+psycopg://")
    assert settings.postgres_app_user in url
    assert settings.postgres_db in url


def test_migrator_database_url_requires_migrator_password() -> None:
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        postgres_app_password="app-secret",
        postgres_migrator_password=None,
    )

    with pytest.raises(ValueError, match="MYLO_POSTGRES_MIGRATOR_PASSWORD"):
        _ = settings.migrator_database_url


def test_missing_app_password_fails_validation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MYLO_POSTGRES_APP_PASSWORD", raising=False)

    with pytest.raises(ValidationError):
        Settings(_env_file=None)  # type: ignore[call-arg]
