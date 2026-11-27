"""Shared pytest fixtures.

The test suite exercises the real Dockerized `mylo-foundation-db` instance
(started via `docker compose -f infra/postgres/docker-compose.yml up -d`),
using credentials read directly from the local `secrets/` files so tests
don't depend on a developer's `.env` being present.
"""

import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
SECRETS_DIR = REPO_ROOT / "secrets"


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
os.environ.setdefault("MYLO_POSTGRES_DB", "mylo_db")
os.environ.setdefault("MYLO_POSTGRES_APP_USER", "mylo_app")
os.environ.setdefault("MYLO_POSTGRES_APP_PASSWORD", _read_secret("mylo_app_password"))
os.environ.setdefault("MYLO_POSTGRES_MIGRATOR_USER", "mylo_migrator")
os.environ.setdefault("MYLO_POSTGRES_MIGRATOR_PASSWORD", _read_secret("mylo_migrator_password"))
