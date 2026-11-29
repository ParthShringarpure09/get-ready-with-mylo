# Operations and production hardening (step 1)

**Status:** Implemented and tested (29 Nov 2026). Docker images built and run end to end in a sandbox (migrations, API, worker, web). CI has not run on GitHub yet: it runs on the first push.
**Code:** `apps/api/{Dockerfile,docker-entrypoint.sh}`, `apps/web/Dockerfile`, `infra/stack/`, `.github/workflows/ci.yml`, `apps/api/src/mylo_api/{account,core/logs.py,core/middleware.py,core/ai_budget.py}`
**Migration:** `apps/api/alembic/versions/d2f6a8c0e4b3_ai_usage_events.py`

## Change record (database design change control)

| Change | Why | Effect on approved design |
| --- | --- | --- |
| New table `ai_usage_events` (id, created_at, user_id, job_id, operation, estimated_cost_usd) | Global monthly cap on AI spend | New operational table. No existing table changed. |
| `ai_usage_events.user_id` → `users.id` **ON DELETE SET NULL** | Spend must survive account deletion, or deleting accounts would reset the month's total. Once the link is cleared, the row holds no personal data. | Follows §7.6 "record the chosen ON DELETE behaviour". |
| `ai_usage_events.job_id` has **no** foreign key | The job row is deleted with its user. | Documented exception. |
| Account deletion policy v1: **immediate hard delete** | §7.6 left the policy open. | Uses the existing CASCADE rules. `users.status = PENDING_DELETION` stays unused for now. |

## Account deletion: `DELETE /api/v1/me`

Body `{"password": "..."}`, with the CSRF header. Steps:

1. Checks the password again (403 `password_incorrect` if wrong). Uses the same throttle as login, so the endpoint can't be used to guess passwords.
2. Deletes the `users` row with SQL. Every user-owned row cascades; spend rows keep their cost with `user_id` set to NULL.
3. After the commit, removes every stored file under `users/<id>/`, in local or S3 storage.
4. Clears the cookies and returns 204.

If step 3 fails, the account is already gone. The log line `account files NOT removed` (ERROR) gives the prefix to delete by hand. A worker job running at that exact moment can leave one file behind, which is the same case.

## Data export: `GET /api/v1/me/export`

A zip containing:

- `account.json`
- `data/<table>.json` for every table holding the user's rows
- `files/`: the user's photos, crops and generated images
- a `README.txt`

Limited to one export per user per 10 minutes. The zip is built in a temporary file that moves to disk past 32 MB.

Tables are found from the schema, not from a hand-written list: every table with `user_id`, plus child tables linked to one by a foreign key. A test fails if a new table can't be reached from a user. Never exported: password hash, session and CSRF token hashes, and the embedding vectors themselves (their metadata rows are included).

## AI spending cap

- **Ledger:** each paid call writes a row with an estimated cost *before* the call. A Postgres advisory lock makes check-and-insert atomic across workers.
- **Cap:** when the month-to-date total (UTC calendar month) would pass `MYLO_AI_MONTHLY_BUDGET_USD` (default $50):
  - new uploads and "regenerate image" get 503 `ai_paused`;
  - confirmed garments skip their product image (`reason: ai_paused`);
  - queued jobs wait (re-checked hourly, no attempt used up);
  - search falls back to keywords.
- **Costs are estimates:** analysis $0.02 (GPT-6.1 Terra), product image $0.08 (gpt-image-2.5 high), text embedding $0.0001, Mylo message $0.003 (GPT-6 Luna), receipt $0.02 per call. Until 29 Nov 2026 the defaults were gpt-5.6-sol and gpt-image-2 high, about 3–4× the cost. All are configurable. Check them against OpenAI's current prices and the token counts stored in `processing_jobs.result`.
- **Not recorded:** search-query embeddings (about $0.000002 each). They are still skipped once the cap is reached.

Month to date: `SELECT sum(estimated_cost_usd) FROM app.ai_usage_events WHERE created_at >= date_trunc('month', now() AT TIME ZONE 'UTC')`.

## Logs

- **Format:** one JSON object per line in production (`MYLO_LOG_JSON` overrides), plain text in development.
- **Request ids:** every API request gets an `X-Request-ID`. A caller's id is reused if it is safe: 8–64 characters, letters, digits, `.`, `_` or `-`. The id appears on every log line for that request. Worker lines carry `job-<id>`.
- **Access log:** one line per request with method, path (never the query string), status and duration. Health probes log at DEBUG.
- **Errors:** an unhandled error returns `{"error": {"code": "internal_error", "request_id": ...}}`. It never includes the exception text. The full traceback goes to the log under the same id.
- **Never logged:** request bodies, cookies, tokens, passwords, image data.

## HTTP hardening

- **API headers:**
  - `nosniff`
  - `X-Frame-Options: DENY`
  - `Referrer-Policy: no-referrer`
  - CSP `default-src 'none'`
  - COOP/CORP `same-origin`
  - `Cache-Control: no-store`, except images, which keep `private, max-age=300`
  - HSTS in production
- **Web headers:** the same basics. There is no CSP yet, because Next.js needs inline scripts; adding one needs nonces.
- **Docs:** `/docs`, `/redoc` and `/openapi.json` are off in production. The app refuses to start in production with `MYLO_EXPOSE_DOCS=true` or `MYLO_COOKIE_SECURE=false`.
- **Client IP for throttling:** set by `MYLO_TRUSTED_PROXY_HOPS`, the number of proxies that *append* to `X-Forwarded-For`. Uvicorn's proxy headers are off. Reason: Next.js passes the client's own `X-Forwarded-For` through unchanged (tested), so trusting it would let anyone pick their IP. Behind one load balancer, set it to 1. With nothing in front (the local stack), use 0; the per-IP login limit then acts as one shared limit.
- **Health:** `/health` checks the process only. `/health/ready` also checks that the database answers (503 if not).
- **Connection pool:** per process, `MYLO_DB_POOL_SIZE` (default 5) plus `MYLO_DB_MAX_OVERFLOW` (5). Keep processes × 10 under Postgres `max_connections`.

## Containers

| Image | Base | Runs as | Notes |
| --- | --- | --- | --- |
| `apps/api/Dockerfile` | `python:3.12-slim-trixie` | `mylo` (uid 10001) | One image for the API (default command), the worker (`python -m mylo_api.worker`) and migrations (`alembic upgrade head`). Locked dependencies; no source tree, tests or uv in the final image. `--build-arg UV_EXTRAS="--extra ml"` adds SigLIP. |
| `apps/web/Dockerfile` | `node:22-trixie-slim` | `node` | Next.js standalone server. `MYLO_API_URL` is a build argument (rewrites are fixed at build time). |

**Secrets:** any `MYLO_<NAME>_FILE=/path` variable is read into `MYLO_<NAME>` by the entrypoint (Docker/Kubernetes secrets). The entrypoint starts as root only to read the files, then drops to `mylo` with `setpriv`. Platforms that inject plain environment variables need nothing extra.

**Full stack locally:** `infra/stack/docker-compose.yml` runs Postgres, then migrations, then the API and worker, then the web app on http://localhost:3000. The database volume is separate from your dev database. See the comments at the top of the file.

**Deploy order:** build the images, run migrations (one-off), then roll the API and worker. Migrations must stay backwards compatible with the running version.

## CI (`.github/workflows/ci.yml`)

Runs on every push and pull request, with no secrets:

- **API:** starts the same Postgres stack as local development, with passwords generated per run; then ruff lint and format check, the full pytest suite, and `pip-audit` (strict, hashes, all extras).
- **Web:** typecheck, production build, `npm audit` (runtime dependencies, high and above).
- **Images:** builds both Dockerfiles and smoke-tests the API image (non-root, imports, migrations present).

At the time of writing, `pip-audit` and `npm audit` found no known vulnerabilities.

## Still to do before real users (needs decisions)

- Hosting and managed Postgres with backups, plus a restore test.
- Email provider, for email verification and password reset.
- Error tracking (e.g. Sentry) and alerting on the ERROR log lines above.
- Login throttling shared across processes (it is per process today).
- Privacy notice, and review of the OpenAI data terms.
