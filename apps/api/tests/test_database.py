import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from mylo_api.config import get_settings
from mylo_api.db.session import SessionLocal, engine


def test_engine_targets_configured_database() -> None:
    settings = get_settings()

    assert engine.url.database == settings.postgres_db
    assert engine.url.username == settings.postgres_app_user


def test_app_role_can_connect_and_query() -> None:
    with SessionLocal() as session:
        result = session.execute(text("SELECT 1")).scalar_one()

    assert result == 1


def test_app_schema_is_available() -> None:
    with SessionLocal() as session:
        exists = session.execute(
            text(
                "SELECT EXISTS ("
                "SELECT 1 FROM information_schema.schemata WHERE schema_name = 'app'"
                ")"
            )
        ).scalar_one()

    assert exists is True


def test_pgvector_extension_is_enabled() -> None:
    with SessionLocal() as session:
        exists = session.execute(
            text("SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector')")
        ).scalar_one()

    assert exists is True


def test_app_role_cannot_modify_schema() -> None:
    with SessionLocal() as session:
        with pytest.raises(DBAPIError, match="permission denied"):
            session.execute(text("CREATE TABLE app.should_not_be_creatable (id serial)"))
            session.commit()
        session.rollback()


def test_session_lifecycle_closes_cleanly() -> None:
    session = SessionLocal()
    try:
        session.execute(text("SELECT 1"))
        assert session.in_transaction()
    finally:
        session.close()

    assert not session.in_transaction()
