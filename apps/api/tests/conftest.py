"""Shared pytest fixtures.

The test suite exercises the real Dockerized `mylo-foundation-db` instance
(started via `docker compose -f infra/postgres/docker-compose.yml up -d`),
using credentials read directly from the local `secrets/` files so tests
don't depend on a developer's `.env` being present.

Two databases exist in that same Postgres cluster:

- ``mylo_db`` — the shared development database. Non-destructive checks
  (connectivity, schema/extension presence, permissions) may read from it,
  but no test may write to it, nor run migrations against it.
- ``mylo_test_db`` — an isolated database, bootstrapped identically (same
  roles, schema, pgvector extension), used by every migration test and by
  any test that creates/mutates rows. See
  ``infra/postgres/init/02-create-test-database.sh``.
"""

import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine

REPO_ROOT = Path(__file__).resolve().parents[3]
API_ROOT = Path(__file__).resolve().parents[1]
SECRETS_DIR = REPO_ROOT / "secrets"

DEV_DB_NAME = "mylo_db"
TEST_DB_NAME = "mylo_test_db"


def _read_secret(name: str) -> str:
    path = SECRETS_DIR / name
    if not path.exists():
        print(f"Local secret file not found: {path}. Is the DB stack set up?", file=sys.stderr)
        raise SystemExit(1)
    return path.read_text().strip()


# Runs at conftest import time (collection), before any test module that
# imports mylo_api.config/db is imported, since Settings() validates
# eagerly at module import in mylo_api.db.session.
os.environ.setdefault("MYLO_ENVIRONMENT", "testing")
os.environ.setdefault("MYLO_POSTGRES_HOST", "localhost")
os.environ.setdefault("MYLO_POSTGRES_PORT", "5433")
os.environ.setdefault("MYLO_POSTGRES_DB", DEV_DB_NAME)
os.environ.setdefault("MYLO_POSTGRES_APP_USER", "mylo_app")
os.environ.setdefault("MYLO_POSTGRES_APP_PASSWORD", _read_secret("mylo_app_password"))
os.environ.setdefault("MYLO_POSTGRES_MIGRATOR_USER", "mylo_migrator")
os.environ.setdefault("MYLO_POSTGRES_MIGRATOR_PASSWORD", _read_secret("mylo_migrator_password"))
# Tests must not inherit local-only overrides from a developer's .env (for
# example MYLO_COOKIE_SECURE=false for curl testing). Environment variables
# take precedence over .env in pydantic-settings, so pin them here.
os.environ["MYLO_COOKIE_SECURE"] = "true"


def run_alembic(*args: str, target_db: str = TEST_DB_NAME) -> subprocess.CompletedProcess[str]:
    """Run an Alembic subcommand against `target_db`.

    Hard safeguard: refuses to run against the shared development database.
    Every migration test must go through this helper rather than invoking
    Alembic directly, so there is exactly one place that can run migrations
    against a database, and it cannot be pointed at `mylo_db`.
    """
    if target_db == DEV_DB_NAME:
        raise RuntimeError(
            f"Refusing to run Alembic against the shared development database "
            f"({DEV_DB_NAME!r}) from tests. Use target_db={TEST_DB_NAME!r}."
        )

    env = os.environ.copy()
    env["MYLO_POSTGRES_DB"] = target_db
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=API_ROOT,
        capture_output=True,
        text=True,
        env=env,
    )


@pytest.fixture
def test_db_engine() -> Iterator[Engine]:
    """A SQLAlchemy engine for `mylo_test_db`, independent of the app's
    module-level engine (`mylo_api.db.session.engine`), which always targets
    the shared development database.
    """
    from mylo_api.config import Settings

    settings = Settings(postgres_db=TEST_DB_NAME)
    assert settings.postgres_db == TEST_DB_NAME  # belt-and-braces

    engine = create_engine(settings.database_url, future=True)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture(scope="session", autouse=True)
def _test_db_at_head() -> None:
    """Bring `mylo_test_db` to the latest revision before any test runs.

    Previously the invariant tests relied on `test_migrations.py` having run
    first; on a fresh database they failed purely because of test order.
    """
    result = run_alembic("upgrade", "head")
    assert result.returncode == 0, result.stderr


from api_helpers import api  # noqa: E402,F401 - registers the `api` fixture
from capture_helpers import run_worker, storage  # noqa: E402,F401 - registers capture fixtures
