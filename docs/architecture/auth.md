# Authentication, user isolation and Phase 2 change record

**Status:** Implemented and tested (Phase 2, 29 Nov 2026)
**Code:** `apps/api/src/mylo_api/auth/`, `core/security.py`, `wardrobe/`
**Migration:** `apps/api/alembic/versions/4c2e9a7b1d05_auth_sessions_and_controlled_values.py`

## Decision

Authentication is built in-house: email and password, Argon2id hashing, and
server-side sessions stored in PostgreSQL. No external identity provider.
`users.password_hash` and `users.identity_provider_subject` stay nullable,
so a provider can be added later without a schema change.

## How it works

| Concern | Implementation |
| --- | --- |
| Password hashing | Argon2id (`argon2-cffi` defaults). Hashes are upgraded transparently on login if parameters change. Passwords must be 12–256 characters. |
| Login timing | Unknown emails still run one Argon2 verification, so response time doesn't reveal which emails exist. Wrong password and unknown email return identical 401 bodies. |
| Session token | 256-bit random value in the `mylo_session` cookie: `HttpOnly`, `Secure`, `SameSite=Lax`, path `/`. The database stores only its SHA-256 hash. |
| Lifetime | 14 days, sliding. `last_seen_at`/`expires_at` refresh at most every 5 minutes, so reads don't write on every request. |
| Logout | Sets `revoked_at` on the session row and clears both cookies. |
| Account status | Only `ACTIVE` users can log in or use an existing session. Suspending a user locks them out immediately. |
| CSRF | Login also issues a CSRF token (readable `mylo_csrf` cookie and response body; hash stored on the session). Every POST/PATCH/DELETE must echo it in `X-CSRF-Token`. |
| Throttling | Login: 10 attempts per email and 50 per IP per 15 minutes. Register: counts against the IP limit. In-process only (see limitations). |
| Errors | One shape: `{"error": {"code", "message"}}`. Validation errors never echo submitted values. |

## User isolation

1. **Identity comes only from the session cookie** (`auth/deps.py: get_auth`). No route accepts a user id from the client as proof of anything.
2. **Every wardrobe service function requires the owner's id.** There is no "load item by id" function without an owner.
3. **Another user's item returns 404, identical to a missing item**, so ids can't be probed.
4. **Clients cannot set `user_id` or `source`.** Request schemas forbid unknown fields; `source` is always `MANUAL` from the API.
5. **The database already enforces** composite-owner triggers and `user_id` immutability (migration `970fe7ad21a4`).

Tests: `apps/api/tests/test_api_isolation.py`. Every `/api/v1` route except register/login is checked for 401 without a session. The route list is read from the OpenAPI schema, so new routes are covered automatically.

## Change-control record (design doc §15)

| # | Entity | Approved design | Change | Reason | Impact |
| --- | --- | --- | --- | --- | --- |
| 1 | New `user_sessions` | Not in the 20 entities | New infrastructure table: `user_id` (FK CASCADE), `token_hash` (unique), `csrf_token_hash`, `expires_at`, `last_seen_at`, `revoked_at`, `user_agent`, `created_at` | Required for in-house sessions | Additive; no existing table changed |
| 2 | `users.status` | Values unresolved (§3.1) | CHECK `ck_users_status_valid`: `ACTIVE`, `SUSPENDED`, `PENDING_DELETION` | Login needs an "is active" rule | Fails to apply if existing rows hold other values |
| 3 | `wardrobe_items.availability_status` | Proposed set (§3.5) | CHECK with that exact set: `AVAILABLE`, `IN_LAUNDRY`, `STORED_AWAY`, `RETIRED` | CRUD API needs validated values | As above |
| 4 | `wardrobe_items.source` | No values given | CHECK: `MANUAL`, `PHOTO_CAPTURE`, `SEED` | CRUD now; photo pipeline (Phase 3) and seed data (Phase 4) next | As above |
| 5 | `categories` | Taxonomy content unresolved | Seeded `taxonomy_version = 'v1'`: 7 parents, 28 leaves, Western wear, deterministic uuid5 ids | Garments must reference a leaf category | Data only; downgrade removes it unless items reference it |

All five were approved by Pa on 29 Nov 2026 ("approve all"). No columns were added to or removed from the 20 approved entities.

## Known limitations

- Throttling counters live in process memory: they reset on restart and aren't shared between processes.
- Registering an existing email returns 409, which reveals that the email is registered. Revisit when email verification is added.
- No email verification or password reset yet.
- Wardrobe item deletion is a hard delete. Object-storage cleanup arrives with storage in Phase 3.
- Verified on PostgreSQL 16 + pgvector during development. Your Docker stack runs PostgreSQL 18: run `uv run pytest` there to confirm.
