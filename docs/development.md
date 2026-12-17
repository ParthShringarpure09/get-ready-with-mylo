# Development setup

Everything needed to run Mylo locally, test it, and fix the usual problems.
For what the system does and why, start with the [README](../README.md) and
the [architecture notes](architecture/).

## Prerequisites

- Python 3.12+
- [uv](https://docs.astral.sh/uv/) for Python dependency/environment management
- Node.js 22+ and npm (web app)
- Docker and Docker Compose

## Initial setup

### 1. Generate local secrets

The Postgres stack reads passwords from files under `secrets/`, which is
gitignored and must never be committed. Generate one random password per
file (run once):

```bash
mkdir -p secrets
for name in mylo_admin_password mylo_app_password mylo_migrator_password; do
  openssl rand -base64 32 > "secrets/$name"
  chmod 600 "secrets/$name"
done
```

### 2. Start PostgreSQL

```bash
cd infra/postgres
docker compose up -d
docker compose ps   # wait for "healthy"
```

This starts `mylo-foundation-db` (PostgreSQL 18 + pgvector) on
`localhost:5433`, backed by the named volume
`mylo_foundation_postgres_data`.

> **Important:** the role/schema/extension bootstrap script in
> `infra/postgres/init/` only runs the **first time** a fresh volume is
> initialised. If you change `secrets/*` or the init script after the
> volume already exists, those changes will **not** be re-applied
> automatically — see [Troubleshooting](#troubleshooting).

### 3. Configure the backend

```bash
cd apps/api
cp .env.example .env
```

Edit `.env` and set `MYLO_POSTGRES_APP_PASSWORD` and
`MYLO_POSTGRES_MIGRATOR_PASSWORD` to match the contents of
`secrets/mylo_app_password` and `secrets/mylo_migrator_password`
respectively. (`secrets/*` is what Docker Compose injects into the
container at init time; `.env` is what host-side tools — the app, Alembic,
pytest — use to connect in from outside the container. They must contain
the same values.)

### 4. Install dependencies

```bash
cd apps/api
uv sync
```

### 5. Run database migrations

```bash
cd apps/api
uv run alembic upgrade head
```

### 6. Start the API, the worker and the web app

Three terminals:

```bash
cd apps/api && uv run python -m uvicorn mylo_api.main:app --reload --port 8001
cd apps/api && uv run python -m mylo_api.worker
cd apps/web && npm install && npm run dev
```

The web app proxies `/api/*` to the API on port 8001 (`MYLO_API_URL`
overrides it). Open `http://localhost:3000`; the API's health check is
`http://localhost:8001/health`. The worker needs `MYLO_OPENAI_API_KEY` in
`apps/api/.env` for photo analysis, product images and the stylist.

To click through everything **without an OpenAI key or any spending**, run
the stand-in API and worker instead (development only):

```bash
cd apps/api && uv run python scripts/fake_api.py      # API on 8001
cd apps/api && uv run python scripts/fake_worker.py   # stand-in models
```

### 7. Run tests

```bash
cd apps/api
uv run pytest
```

Tests connect to the real Dockerized database (reading credentials directly
from `secrets/`), so the Postgres stack must be running first.

See `apps/api/README.md` for backend-specific details.

## Run the whole app in containers

Database, migrations, API, worker and web app, configured as in production
(docs off, JSON logs). It uses its own database volume, separate from the
development one.

```bash
printf '%s' "$OPENAI_API_KEY" > secrets/openai_api_key   # once
docker compose -f infra/stack/docker-compose.yml up --build -d
open http://localhost:3000
```

Operations, deletion/export, spending cap and CI: `docs/architecture/operations.md`.

## Troubleshooting

**I changed the init script / secrets but the database didn't pick it up.**
PostgreSQL only runs `docker-entrypoint-initdb.d` scripts when the data
directory is empty (first boot on a fresh volume). To force re-initialisation
you must remove the `mylo_foundation_postgres_data` volume — this destroys
all data in it, so only do this in local/throwaway environments and never
without being sure:

```bash
cd infra/postgres
docker compose down
docker volume rm mylo_foundation_postgres_data
docker compose up -d
```

**Port 5433 already in use.** Another process is bound to it; stop that
process or check `docker ps` for a stale `mylo-foundation-db` container.

**Alembic can't connect / authentication failed.** Confirm
`MYLO_POSTGRES_MIGRATOR_PASSWORD` in `apps/api/.env` matches
`secrets/mylo_migrator_password` exactly, and that the stack is healthy
(`docker compose ps` in `infra/postgres`).

**`relation "app.<table>" does not exist`.** Run `uv run alembic upgrade head`
from `apps/api`.

## Security considerations

- `secrets/` is gitignored and must never be committed. It is also excluded
  from search indexing by convention — do not paste its contents into
  chat, logs, or commit messages.
- `mylo_app` (used by the running application) has read/write access to the
  `app` schema only and **cannot** create or alter tables — schema changes
  are only possible via `mylo_migrator` (Alembic).
- `public` schema privileges are revoked from `PUBLIC`, so new roles don't
  implicitly gain access to it.
- Required configuration (e.g. `MYLO_POSTGRES_APP_PASSWORD`) is validated at
  application startup via pydantic-settings; the app fails fast with a clear
  error rather than starting in a misconfigured state.
