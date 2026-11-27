# mylo-api

Backend API for Get Ready With Mylo — FastAPI + SQLAlchemy 2.x + Alembic,
backed by PostgreSQL 18 with pgvector.

See the [root README](../../README.md) for full setup instructions
(generating secrets, starting PostgreSQL). This document covers backend
specifics.

## Project layout

```text
apps/api/
├── alembic/              Migration environment
│   ├── env.py            Configured for the `app` schema + migrator role
│   └── versions/
├── alembic.ini
├── src/mylo_api/
│   ├── main.py            FastAPI app, lifespan, /health
│   ├── config.py          Settings (pydantic-settings, MYLO_* env vars)
│   └── db/
│       ├── base.py        Declarative Base, bound to the `app` schema
│       └── session.py     Engine, SessionLocal, get_db() dependency
├── tests/
├── .env.example
└── pyproject.toml
```

## Configuration

All configuration is environment-based via `MYLO_*` variables (see
`.env.example`), loaded with `pydantic-settings`. Required variables with
no default (e.g. `MYLO_POSTGRES_APP_PASSWORD`) cause a validation error at
startup if missing — this is intentional fail-fast behaviour, not a bug.

| Variable | Default | Notes |
| --- | --- | --- |
| `MYLO_ENVIRONMENT` | `development` | `development` \| `testing` \| `production` |
| `MYLO_POSTGRES_HOST` | `localhost` | |
| `MYLO_POSTGRES_PORT` | `5433` | Host-mapped port from `infra/postgres/docker-compose.yml` |
| `MYLO_POSTGRES_DB` | `mylo_db` | |
| `MYLO_POSTGRES_APP_USER` | `mylo_app` | Read/write, no DDL |
| `MYLO_POSTGRES_APP_PASSWORD` | *(required)* | Must match `secrets/mylo_app_password` |
| `MYLO_POSTGRES_MIGRATOR_USER` | `mylo_migrator` | Used by Alembic only |
| `MYLO_POSTGRES_MIGRATOR_PASSWORD` | *(required for migrations)* | Must match `secrets/mylo_migrator_password` |
| `MYLO_SQLALCHEMY_ECHO` | `false` | Log SQL statements |

## Database access

- All ORM models should inherit from `mylo_api.db.base.Base`, which binds
  its metadata to the `app` schema explicitly (not `public`).
- Use the `get_db` FastAPI dependency (`mylo_api.db.session.get_db`) to get
  a request-scoped `Session` in route handlers.
- The engine uses `pool_pre_ping=True` for resilient connections across
  idle periods/restarts.

## Migrations (Alembic)

Alembic connects using the **migrator** role (`MYLO_POSTGRES_MIGRATOR_*`),
which owns the `app` schema. The application role (`mylo_app`) cannot run
DDL by design.

```bash
uv run alembic upgrade head              # apply migrations
uv run alembic revision --autogenerate -m "add something"   # new migration
uv run alembic current                   # show current revision
```

The `version_table_schema` is set to `app`, and `include_schemas=True`
restricts autogenerate to the `app` schema (so it won't try to manage
tables outside Mylo's control). The existing baseline migration
(`alembic/versions/36197e75b240_baseline.py`) is intentionally empty: the
`app` schema, roles, and pgvector extension are bootstrapped once by
`infra/postgres/init/01-create-roles.sh` at container init, not by Alembic.
No product tables exist yet.

## Running the app

```bash
uv run uvicorn mylo_api.main:app --reload
```

## Tests

```bash
uv run pytest
```

The suite requires the Dockerized `mylo-foundation-db` stack to be running
(`docker compose up -d` in `infra/postgres`) and reads credentials directly
from `../../secrets/*` via `tests/conftest.py`, independent of a
developer's local `.env`. It covers:

- `/health` endpoint behaviour
- Settings validation (required fields, URL construction)
- Live DB connectivity via the app role
- `app` schema and pgvector extension availability
- That the app role cannot run DDL (permission denied as expected)
- Session open/close lifecycle
- Running `alembic upgrade head` end-to-end

## Code quality

```bash
uv run ruff check .
uv run ruff format .
```

## Known issues / follow-ups

- Tests run against the shared dev database rather than a dedicated test
  database — acceptable at this foundation stage (no product data exists
  yet), but worth revisiting once real tables/data exist.
- FastAPI's `TestClient` emits a `StarletteDeprecationWarning` about a
  future `httpx` → `httpx2` transition; this is upstream and non-blocking.
