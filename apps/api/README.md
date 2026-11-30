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
│   ├── main.py            FastAPI app, lifespan, /health, router wiring
│   ├── config.py          Settings (pydantic-settings, MYLO_* env vars)
│   ├── core/              security, errors, rate limiting, logs, middleware, AI budget
│   ├── auth/              register/login/logout/me, sessions, CSRF, profile
│   ├── account/           delete my account, export my data
│   ├── assistant/         "Ask Mylo" wardrobe chat: tools, colour families, OpenAI loop
│   ├── wardrobe/          owner-scoped wardrobe item CRUD, categories
│   ├── media/             image validation (EXIF strip), private storage
│   ├── intelligence/      OpenAI garment analyzer + structured output schema
│   ├── jobs/              Postgres job queue + garment-photo job handler
│   ├── captures/          uploads, jobs, capture review (confirm/reject)
│   ├── search/            hybrid wardrobe search (filters + BM25 + vectors)
│   ├── seed.py            idempotent dev sample wardrobes (seed_data.py)
│   ├── worker.py          background worker entry point
│   ├── models/            SQLAlchemy models (20 product entities + user_sessions)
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
| `MYLO_SESSION_TTL_DAYS` | `14` | Sliding session lifetime |
| `MYLO_COOKIE_SECURE` | `true` | Keep `true`; browsers accept Secure cookies on http://localhost |
| `MYLO_LOGIN_MAX_ATTEMPTS_PER_EMAIL` | `10` | Per 15-minute window |
| `MYLO_LOGIN_MAX_ATTEMPTS_PER_IP` | `50` | Per 15-minute window |
| `MYLO_OPENAI_API_KEY` | *(required by the worker)* | Garment analysis |
| `MYLO_OPENAI_VISION_MODEL` | `gpt-6.1-terra` | Photo analysis (check with the golden set before changing) |
| `MYLO_OPENAI_IMAGE_MODEL` | `gpt-image-2.5-sunburst` | Product-image reconstruction (compare with `scripts/compare_image_models.py`) |
| `MYLO_RECONSTRUCTION_ENABLED` | `true` | Generate images for confirmed garments |
| `MYLO_RECONSTRUCTIONS_PER_USER_PER_DAY` | `30` | Cost guardrail |
| `MYLO_STORAGE_BACKEND` | `local` | `local` or `s3` (S3, R2, MinIO) |
| `MYLO_STORAGE_DIR` | `var/storage` | Private photo storage when local (gitignored) |
| `MYLO_S3_BUCKET`, `MYLO_S3_ENDPOINT_URL`, `MYLO_S3_REGION` | | S3 settings (endpoint only for MinIO/R2) |
| `MYLO_S3_ACCESS_KEY_ID`, `MYLO_S3_SECRET_ACCESS_KEY` | | Or the standard `AWS_*` variables |
| `MYLO_UPLOADS_PER_USER_PER_DAY` | `20` | Cost guardrail |
| `MYLO_OPENAI_CHAT_MODEL` | `gpt-6-luna` | Wardrobe assistant model; empty = the vision model (docs/architecture/assistant.md) |
| `MYLO_ASSISTANT_MESSAGES_PER_USER_PER_DAY` | `50` | Assistant daily message limit |
| `MYLO_OPENAI_RECEIPT_MODEL` | vision model | Reading receipts (docs/architecture/receipts.md) |
| `MYLO_OPENAI_GUIDE_MODEL` | chat model | Homepage guide (docs/architecture/guide.md) |
| `MYLO_OPENAI_STYLIST_MODEL` | chat model | Personal Stylist steps; more settings in docs/architecture/stylist.md |
| `MYLO_RECEIPTS_PER_USER_PER_DAY` | `20` | Receipt reading daily limit |
| `MYLO_AI_MONTHLY_BUDGET_USD` | `50` | Global cap on estimated AI spend per calendar month (all users) |
| `MYLO_AI_COST_*_USD` | `0.02` / `0.08` / `0.0001` / `0.003` / `0.02` | Per-call estimates: photo analysis / product image / text embedding / Mylo message / receipt |
| `MYLO_LOG_LEVEL`, `MYLO_LOG_JSON` | `INFO`, on in production | JSON lines with request ids |
| `MYLO_EXPOSE_DOCS` | off in production | `/docs`, `/redoc`, `/openapi.json` |
| `MYLO_TRUSTED_PROXY_HOPS` | `0` | Proxies that append to `X-Forwarded-For` (1 behind a load balancer) |
| `MYLO_DB_POOL_SIZE`, `MYLO_DB_MAX_OVERFLOW` | `5`, `5` | Connections per process |
| `MYLO_<NAME>_FILE` | | In containers: read `MYLO_<NAME>` from this file (Docker secrets) |

## Containers

`Dockerfile` builds one image for the API, the worker and migrations; see
`docs/architecture/operations.md` and `infra/stack/docker-compose.yml`.

```bash
docker build -t mylo-api .
docker run --rm mylo-api alembic upgrade head        # with MYLO_* settings
docker run --rm mylo-api python -m mylo_api.worker
```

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

Interactive API docs: http://localhost:8000/docs. Log in with
`POST /auth/login`, then click **Authorize** and paste the returned
`csrf_token` into `X-CSRF-Token`; the session cookie is sent automatically.
For plain-http local testing set `MYLO_COOKIE_SECURE=false` in `.env`.

Background worker (photo analysis, product images, embeddings), in a second terminal:

```bash
uv run python -m mylo_api.worker
uv sync --extra ml   # optional, once: enables SigLIP image embeddings
```

Measure garment analysis on the golden set (`eval/golden/README.md`):

```bash
uv run python -m mylo_api.evaluation --dataset ../../eval/golden --repeats 3
```

Sample data for development (two accounts, 25 garments each):

```bash
MYLO_SEED_PASSWORD='a long dev password' uv run python -m mylo_api.seed
```

## API (v1)

All routes are under `/api/v1`. Errors always look like
`{"error": {"code": "...", "message": "..."}}`.

| Method | Path | Auth | Notes |
| --- | --- | --- | --- |
| POST | `/auth/register` | public | `{email, password}`; password 12–256 chars; 409 if email taken |
| POST | `/auth/login` | public | Sets `mylo_session` (HttpOnly) + `mylo_csrf` cookies; returns `csrf_token` |
| POST | `/auth/logout` | session + CSRF | Revokes the session |
| GET | `/auth/me` | session | User + profile |
| GET / PATCH | `/me/profile` | session (+ CSRF for PATCH) | locale, style/sizing preferences, settings |
| GET | `/categories` | session | v1 taxonomy with `is_leaf` |
| GET | `/wardrobe/items` | session | Filters: `category_id`, `availability_status`; cursor pagination (`limit`, `cursor`). `?ids=a,b,…` (up to 100) returns which of those garments still exist: used to keep Mylo's conversation in step with the database |
| POST | `/wardrobe/items` | session + CSRF | `{category_id (leaf), title, attributes?, availability_status?}`; `source` is always `MANUAL` |
| GET / PATCH / DELETE | `/wardrobe/items/{id}` | session (+ CSRF for writes) | Another user's item returns 404 |
| GET | `/wardrobe/items/{id}/image` | session | `?variant=original` (photo crop, default) or `generated` (AI product image) |
| POST | `/wardrobe/items/{id}/reconstruct` | session + CSRF | Regenerate the clean product image |
| GET | `/wardrobe/basics` | session | Basic wardrobe: everyday garments (T-shirts, jeans…) with colours, each marked `owned` |
| POST | `/wardrobe/basics` | session + CSRF | `{picks: [{key, colour}]}` (1–60): adds ticked basics as manual items; ones already owned are skipped. Each basic has `fit`: `men`, `women` or `unisex` |
| POST | `/receipts/read` | session + CSRF | Receipt photo (multipart `file`): the wearable lines found, for the owner to tick. Needs AI consent; one paid call; nothing is stored |
| POST | `/receipts/add` | session + CSRF | `{store?, purchase_date?, lines: [{name, category_id, colour_name?, colour_hex?, size?, price?, currency?}]}` (1–50): adds the ticked lines as manual items |
| POST | `/uploads` | session + CSRF | Photo upload, returns `job_id` (see `docs/architecture/garment-capture.md`) |
| GET | `/uploads/{id}/image`, `/jobs/{id}` | session | Original photo; job status |
| GET | `/captures`, `/captures/{id}`, `/captures/{id}/image` | session | Garments found in photos, awaiting review. Live fields: `in_wardrobe` (confirmed captures: whether the garment still exists), `duplicate_of` (pending captures: an owned garment that looks the same) and `previously_removed` / `previous` (deleted earlier, offered back after the photo was sent again) |
| POST | `/captures/{id}/confirm`, `/captures/{id}/reject` | session + CSRF | Confirm adds the garment to the wardrobe |
| POST | `/search` | session + CSRF | Hybrid search in your own wardrobe (see `docs/architecture/search.md`) |
| POST | `/guide/chat` | session + CSRF | Homepage guide about Mylo itself, `mode` `home` or `project`; no wardrobe access (see `docs/architecture/guide.md`) |
| * | `/stylist/...`, `/outfits/...` | session (+ CSRF for writes) | Personal Stylist chat, turn events (SSE), swaps, style rules, saved outfits (see `docs/architecture/stylist.md`) |

**CSRF:** every POST/PATCH/DELETE from a signed-in client must send the
`mylo_csrf` cookie's value in an `X-CSRF-Token` header.

See `docs/architecture/auth.md` for the design and its change-control record.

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
- Phase 2 (`test_api_*.py`, `test_controlled_values.py`): auth flows, cookie
  flags, password/token storage, CSRF, throttling, profile, wardrobe CRUD,
  pagination, the approved CHECK values, and cross-user isolation. Every
  `/api/v1` route except register/login is checked for 401 when
  unauthenticated, read automatically from the OpenAPI schema.

- Phase 3a (`test_capture_flow.py`, `test_intelligence_unit.py`): upload
  validation, EXIF/GPS stripping, consent, quota, duplicate detection, the
  full photo → job → capture → wardrobe flow with a fake analyzer, retries,
  stale-job recovery, SKIP LOCKED, and capture privacy between users.
  `test_openai_live.py` calls the real OpenAI API and is skipped unless
  `MYLO_RUN_LIVE_AI=1` (add `MYLO_RUN_LIVE_IMAGE=1` for image generation).
- Phase 3b (`test_reconstruction.py`): product-image jobs on confirm,
  facts-only prompts, colour-fidelity scoring (CIEDE2000 against published
  reference values), retries, regeneration rules, idempotent retries, and
  privacy between users; both OpenAI clients are tested with stubbed SDKs.

- Phase 3c/4 (`test_search_and_seed.py`): embedding jobs, checksum skipping,
  retries, hybrid search ranking and filters, keyword fallback, search
  isolation, and the seed (repeatable, separate users, refuses production).

- Garment-intelligence polish: white-balanced colour check (tested on a
  synthetic warm cast), HEIC uploads, docs security schemes, evaluation
  scoring (`test_evaluation.py`), and S3 storage incl. the whole photo
  pipeline on a mocked bucket (`test_storage_s3.py`).

API tests write to `mylo_test_db` only and delete the users they create.
A session-scoped fixture migrates `mylo_test_db` to head before any test,
so the suite passes on a fresh database regardless of test order.

## Code quality

```bash
uv run ruff check .
uv run ruff format .
```

## Known issues / follow-ups

- Login throttling is in-process memory: it resets on restart and is not
  shared between API processes. Move it to Redis/Postgres before scaling out.
- Registration returns 409 for an existing email, which reveals that the
  email is registered. Acceptable until email verification exists; then
  switch to a generic "check your inbox" response.
- Deleting a wardrobe item is a hard delete (assets, embeddings and outfit
  links cascade in the DB). Object-storage files will need deleting too once
  storage exists (Phase 3).
- FastAPI's `TestClient` emits a `StarletteDeprecationWarning` about a
  future `httpx` → `httpx2` transition; this is upstream and non-blocking.
