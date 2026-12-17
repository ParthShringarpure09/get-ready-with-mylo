# Mylo: project dossier (for employers and engineers)

Everything here is taken from the Mylo repository: its code, migrations,
configuration, tests and architecture documents. Status words mean:
**Built** (in the code and tested), **Partly built** (in the code, with a
stated gap), **Planned** (designed or announced, not built).

## 1. Product

- **What it is:** "Get Ready With Mylo", a digital-wardrobe web app with a
  character, Mylo, as the main interface. People catalogue the clothes they
  own and manage them by talking to Mylo.
- **Problem:** people don't know what they own, buy duplicates and struggle
  to plan outfits. Cataloguing a wardrobe by hand is too tedious, so Mylo
  makes it a matter of taking photos.
- **Target users:** people who want an organised, searchable view of their
  own clothes, then help deciding what to wear and what to pack.
- **Stage:** working prototype in active development (development started
  in November 2026). Not yet launched to real users; the "before real
  users" list is in section 9.

### Feature status

| Feature | Status |
| --- | --- |
| Accounts (email and password), sessions, account deletion, data export | Built |
| Digital wardrobe: grid, filters, garment page, edit, availability, delete | Built |
| Add garments from photos (AI analysis, user review, crops of the real photo) | Built |
| Clean product images generated from the photo, with a colour-fidelity check | Built |
| Add everyday basics without photos (drawn illustrations) | Built |
| Add garments from a receipt or order screenshot | Built |
| Mylo wardrobe chat (questions, edits, confirmed removals, adding clothes) | Built |
| Duplicate detection (same photo, similar garment) and re-adding deleted garments | Built |
| Hybrid wardrobe search (keywords, meaning, filters) | Built; ranking quality not yet measured |
| "Items like this one" from image embeddings | Partly built: optional per worker (needs the ML extra) |
| Homepage with animated Mylo, and this guide chat | Built |
| Golden-set evaluation harness for garment analysis | Built; the labelled set is still small (one photo) |
| Personal Stylist: a tool-using agent, up to three wardrobe-only looks, server-side validation, saved outfits, swaps, learning | Built (tested with a rule-based stand-in agent; live model quality not yet measured) |
| Outfit shown on a mannequin (your own garments layered on a fixed figure) | Built |
| Mylo pose artwork for the Stylist | Partly built: the Stylist shows Mylo and live status lines; final pose artwork not drawn yet |
| Travel Suitcase (packing lists) | Planned. "Coming soon" page only |
| Daily Fashion News | Planned. "Coming soon" page only |
| Shopping lists, purchases, subscriptions | Planned. Tables exist in the approved design; unused |
| Email verification, password reset | Planned |
| Hosting, managed database with backups, error tracking | Planned (needs decisions) |

Outfit recommendations live in the Personal Stylist (section 3); the
wardrobe chat on other pages handles the wardrobe itself.

## 2. Architecture overview

A **modular monolith**: one PostgreSQL database, one FastAPI backend, one
background worker process, one Next.js web app. No microservices. Redis and
Celery are deferred to a later stage.

```
Browser ── Next.js web app ──/api/*──▶ FastAPI API ──▶ PostgreSQL + pgvector
                                           │                 ▲
                                           ▼                 │
                                   Object storage ◀── Worker (job queue in Postgres)
                                   (local or S3)        │
                                                        ▼
                                                 OpenAI APIs (analysis, images,
                                                 embeddings, chat)
```

### Frontend (apps/web)
- Next.js 16 (App Router), React 19, TypeScript. No UI component library:
  hand-written CSS with design tokens; Geist font (Caveat for one
  handwritten note).
- The browser talks only to the web app: `/api/*` is proxied to the API by
  Next.js rewrites, so the session cookie is first-party and no CORS is
  needed.
- A shared client-side "hub" (React context) holds the wardrobe chat, photo
  jobs it follows by polling, and a live view of garments the conversation
  mentions. **The database is the source of truth:** every change fires a
  "wardrobe changed" event and screens re-read from the API, so a deleted
  garment can't linger as "Added".
- The homepage Mylo is four transparent image layers (body, head, head with
  eyes closed, hand) animated with CSS around their joints: wave, breathing,
  head sway, random blinks, a "thinking" pose; reduced motion is respected.
- Pages: home, wardrobe, garment page, review, account, sign-in, the
  Stylist (full-page chat, outfit cards, saved outfits, style rules), and
  coming-soon pages for travel and news.
- The Stylist streams each turn's progress with Server-Sent Events
  (resumable by event id, with a polling fallback): every tool the agent
  calls appears as a live status line ("Checking the Glasgow weather…").
  Looks are flipped with tabs and shown on a mannequin: Mylo product images
  are cut out of their white background in the browser (flood fill from
  the edges) and layered in slot order.

### Backend (apps/api)
- Python 3.12, FastAPI, SQLAlchemy 2, Alembic, Pydantic v2 and
  pydantic-settings, psycopg 3, Pillow (plus pillow-heif for iPhone HEIC),
  NumPy, boto3, the OpenAI Python SDK. Managed with uv.
- Feature modules: auth, account, wardrobe, captures (photo pipeline),
  intelligence (analysis, images, embeddings, colour fidelity), jobs,
  search, receipts, assistant (wardrobe chat), guide (this chat),
  evaluation.
- REST API under `/api/v1`, one error shape
  `{"error": {"code", "message"}}`, request ids on every request.

### Database
- PostgreSQL (18 in the Docker stack; also tested on 16) with pgvector, all
  tables in an `app` schema. Three roles: admin (bootstrap), migrator
  (Alembic only) and app (read/write, cannot change the schema).
- Schema follows a written database design with **20 approved entities**
  (users, profiles, categories, wardrobe items, garment assets, embeddings,
  capture records, outfits and more). Additions go through a recorded change
  control: user sessions, media uploads, processing jobs and an AI-usage
  ledger were added that way. 11 Alembic migrations.
- Integrity in the database itself: named CHECK constraints for status
  values, composite-owner triggers so rows can't point at another user's
  data, `user_id` immutability, ON DELETE CASCADE as the deletion policy.
- Category taxonomy v1: 7 parent categories, 30 leaf categories (Western
  wear), deterministic ids.

### Background jobs
- The job queue is a Postgres table (`processing_jobs`), claimed with
  `FOR UPDATE SKIP LOCKED`. Kinds: photo analysis, product-image
  generation, embedding, styling turn. A worker can be limited to some
  kinds (`--kinds STYLING_TURN`), so a long photo analysis never holds up
  a chat.
- Up to 3 attempts with backoff (30 s, then 60 s); a job stuck in
  processing for 10 minutes is reclaimed; results commit in the same
  transaction that marks the job complete, so retries are idempotent.

### Storage
- Images live in object storage, never in the database: a private local
  directory, or a private S3-compatible bucket (AWS S3, Cloudflare R2,
  MinIO) with server-side encryption. Served only through authorised routes
  with `Cache-Control: private`. The S3 backend is tested against a mocked
  S3 (moto), not yet against a real bucket.

## 3. AI and ML

All model calls go through small provider interfaces (Python Protocols).
OpenAI is the runtime provider; tests use fakes, so the suite needs no
network or key. Every call uses `store=False`.

### Garment analysis (photo to structured garments)
- OpenAI Responses API with **Structured Outputs**: the model must return a
  Pydantic-validated schema. Default model `gpt-6.1-terra` (configurable;
  first verified live with `gpt-5.6-sol`). The photo is downscaled to 2048 px
  on the longest side.
- Per garment: name and short name, one of the 30 categories, bounding box,
  visibility, cut off by frame, main subject or incidental, primary and
  secondary colours with hex, pattern, fabric appearance, construction
  details (lapel, collar, buttons, pockets…), heel height band for shoes,
  fit, formality 1–5, occasions, seasons, and four descriptions.
- **Honesty by design:** every attribute carries a `basis` of observed,
  inferred or unknown; hidden details must be unknown with no value (the
  parser enforces it). No confidence numbers are stored, because model
  confidence isn't calibrated. Partly hidden garments are kept but flagged
  "needs a better photo".
- Crops are cut from the **real photo** using the boxes; the user confirms
  each garment before it enters the wardrobe.
- Prompt and schema are versioned (prompt v6, schema v4) and every garment
  stores its provenance: model, prompt version, schema version, job, upload
  and capture ids.

### Clean product images
- OpenAI Image API edit endpoint (default `gpt-image-2.5-sunburst`) with
  the original photo and the crop as references. The prompt is built from
  facts only (user corrections, then observed attributes) and tells the
  model to keep unseen areas plain rather than invent details.
- **Colour-fidelity check:** CIEDE2000 (ΔE00) between the generated
  garment's dominant colour and a reference measured from real pixels:
  the photo is white-balanced (shades-of-grey estimate), the crop's pixels
  are grouped into 4 colour clusters, and the garment's cluster median is
  the reference. ΔE00 ≤ 10 passes, otherwise "review" (threshold
  provisional until calibrated).
- Generated images are always labelled as generated, in the API (a response
  header) and in the app. Attributes are never re-derived from them.

### Duplicate detection and the garment lifecycle
- **Same photo:** uploads are normalised and hashed (SHA-256), unique per
  user. Sending the same photo again reuses its analysis: no second model
  call, no second charge.
- **Similar garment:** a garment waiting for review is compared with owned
  garments: same category, overlapping colour family, and either similar
  names (word overlap ≥ 0.34) or colours within ΔE00 8. The app then asks
  "You may already have this".
- **Lifecycle:** a garment can be active, deleted or new. Deleting a
  garment leaves a note on its capture record (its name, category and the
  owner's corrections). If the same photo is sent again, garments still in
  the wardrobe are reported as already there (never duplicated), deleted
  ones are offered back and restored as the owner left them (their crop is
  re-cut from the kept original photo), and garments marked "not mine"
  stay so.
- Basics carry a key, so the same basic can't be added twice.

### Colour understanding
Colour questions need exact answers, so colour families are rules, not
model output: family words in the colour name win ("olive grey" belongs to
both), otherwise the hex is matched to the nearest of 20 reference colours
by CIEDE2000.

### Embeddings and search
- Text: OpenAI `text-embedding-3-small` (1536 dims) over a deterministic
  search text (title, category, colour, pattern, fabric, details, occasions,
  seasons, formality, descriptions; unknown attributes excluded).
- Image (optional): SigLIP 2 base, `google/siglip2-base-patch16-224`
  (768 dims), run locally in the worker with PyTorch.
- `POST /search` fuses structured filters, BM25 keyword scoring and cosine
  similarity with **Reciprocal Rank Fusion** (k = 60). If the embedding
  provider is unavailable it falls back to keywords and says so.
- **No ANN index on purpose:** searches are always inside one user's
  wardrobe (tens to hundreds of rows), where an exact scan is fast and
  fully accurate; an HNSW index would filter after the index search and
  could miss items.
- Vectors record the model, dimensions and a checksum of their input, so
  unchanged garments are never re-embedded.

### Mylo wardrobe chat (LLM with tools)
- Responses API tool-calling loop, default model `gpt-6-luna`. Five tools:
  find garments (exact filters and season, with exact totals), wardrobe
  summary, garment details, update garment, request removal.
- The model never touches the database: our code runs each tool for the
  signed-in user only. Up to 5 tool rounds; the last forbids tools.
- Structured reply `{reply, garment_ids}`; the server keeps only ids the
  tools returned in that turn, so it can't show an invented or foreign
  garment. Updates are read back and only the stored result is reported.
  Removal never deletes: the user taps Remove.
- Conversations are not stored on the server; the browser sends recent
  messages.

### Receipt reading
One Structured Outputs call; nothing is stored. "Privacy by schema": the
output schema has no fields for names, addresses or card or order numbers,
so they can't come back. A test keeps it that way.

### Personal Stylist (the main feature)
Mylo is a **tool-using agent** (Responses API, structured final answer),
run as one background job per message.
- **Tools, all scoped to the signed-in user:** style profile (hard rules
  and learned colour preferences), wardrobe overview, wardrobe search
  (filters plus ranking by meaning with pgvector text embeddings; pieces
  that break a rule or are in the laundry are listed apart with the reason
  in words), garment details, venue lookup (OpenStreetMap Nominatim),
  weather for that place and hour (Open-Meteo; source and fetch time
  stored), saved outfits, an outfit checker, and "remember for this chat"
  (ruled-out pieces, stated rules).
- **Method in the instructions:** rules first, look things up rather than
  ask, search each slot from at least two angles, build up to three
  genuinely different looks, run the checker on every look and fix what it
  reports. **Dress first, ask after:** a missing detail becomes one
  question at the end of the reply, never a gate before the outfits.
- **The server has the last word:** a deterministic validator checks every
  look (every id is the user's and usable, the outfit is complete, it suits
  the forecast, the hard rules hold: highest heel, covered arms, colours
  avoided). Failing looks go back to the agent once with the problems;
  whatever still fails is dropped, and if nothing passes the user gets an
  honest message. An invalid outfit is never shown.
- **Voice and safety:** playful only when the occasion allows (serious
  occasions get no jokes, and the server strips emoji), no stereotypes,
  proportion only in positive terms, stand-ins named honestly, missing
  pieces only as a "worth adding" note.
- At most 10 tool rounds (the last forbids tools) and one review round;
  about 5-12 calls on a cheaper model per reply, reserved on the spending
  ledger before the job runs, with a daily limit per user.
- Swaps are deterministic (no model call): only garments that keep the
  outfit valid are offered. Saves, swaps, wears, "another look" and
  dislikes are feedback events; colour preferences are inferred from them
  with a confidence and kept apart from the user's stated rules.
- Saved outfits snapshot their slots, so a garment deleted later is flagged
  instead of silently vanishing.
- **Fixed during the rebuild:** the first version (understand, plan,
  retrieve, style) crashed on every build once a text embedder was
  configured, because it called a method the embedder doesn't have; the
  tests had run without one. A regression test now runs with an embedder.

### This guide chat
A separate endpoint with its own instructions and no tools: it can't see
any wardrobe data. Its answers are grounded in this dossier (and a shorter
product guide in welcome mode).

### Evaluation
A golden-set harness (`python -m mylo_api.evaluation`) measures garment
recall and precision, category and visibility accuracy, colour ΔE,
hallucinated hidden details, and stability across repeated runs. The
labelled set currently has one photo, so **there are no published accuracy
figures yet**. Run-to-run variance was observed (a waistcoat found in one
run and missed in the next), which is why stability is measured.

## 4. Engineering decisions and why

- **Modular monolith, Postgres job queue:** the simplest thing that is
  correct at this stage. The queue table is designed to stay if Celery is
  added later.
- **In-house auth:** email and password with Argon2id, server-side sessions
  in Postgres (only a SHA-256 of the token stored), 14-day sliding expiry,
  CSRF tokens on every write, login throttling; unknown emails still run a
  password check, so response times don't reveal which emails exist.
- **Structured outputs everywhere,** validated by Pydantic: no parsing of
  free text from models.
- **Provider boundaries as interfaces,** so tests run on fakes and swapping
  a provider means writing one class.
- **Cost control:** every paid call writes an estimated cost to a ledger
  *before* the call, under a Postgres advisory lock; a monthly cap (default
  $50) pauses new AI work with a clear message; per-user daily limits on
  uploads (20), product images (30), chat messages (50) and receipts (20).
- **Privacy:** consent before any photo is sent to a model; EXIF and GPS
  stripped on upload; `store=False` on model calls; full data export (zip)
  and immediate hard account deletion including stored files.
- **Isolation:** identity only from the session cookie; every service
  function requires the owner's id; another user's data returns 404 exactly
  like missing data; tests check every route for this automatically.

## 5. Error handling

- One error shape; unhandled errors return a code and request id, never the
  exception text (the full traceback goes to the log under the same id).
- Provider failures become friendly 502 or 503 responses and the app offers
  "Try again"; search degrades to keywords; queued jobs wait while the
  spending cap is reached.
- JSON logs in production; request bodies, cookies, tokens, passwords and
  image data are never logged.

## 6. Testing and quality

- Over 330 automated backend tests (pytest) against a real PostgreSQL with
  pgvector, using fake AI providers. Opt-in live tests call the real models.
- Browser tests (Playwright) for the main journeys: sign-up, homepage,
  photos, review, wardrobe, chat, account, and the Stylist (looks, tabs,
  mannequin, swaps, saves, follow-ups, refresh mid-reply, phone layout).
- Ruff for lint and formatting; TypeScript typecheck and production build.
- A GitHub Actions workflow runs lint, the test suite, `pip-audit`,
  `npm audit` and both Docker image builds.
- Docker images run as non-root users; one API image serves the API, worker
  and migrations. `infra/stack` runs the whole app locally as in production.

## 7. Scalability

- Ready: stateless API processes, a worker pool that can grow (SKIP LOCKED
  claiming), connection pooling, object storage, per-user exact vector
  search that is fast at wardrobe scale.
- Known limits, documented: login and message throttling are per process
  (to move to the database or Redis with several processes); keyword
  scoring runs in Python (move to a stored tsvector if wardrobes grow);
  revisit vector indexing at many thousands of items per user.

## 8. Challenges solved (from the project records)

- **Colour drift that passed the check:** a generated tie looked too peach
  but passed, because the reference was the model's own colour reading.
  The photo had a warm colour cast. Fix: measure the reference from real,
  white-balanced pixels; the same render then scored ΔE 12 ("review"),
  matching what a person sees.
- **Details assigned to the wrong garment** (a button counted on both a
  jacket and the waistcoat under it): prompt v2 makes each visible detail
  belong to exactly one garment, or be unknown on both.
- **Stale UI state** (a garment shown as "Added" after deletion): moved to
  "the database is the source of truth" with live re-reads.
- **Deleted garments couldn't be added back** from the same photo: added the
  garment lifecycle described in section 3.
- **Client IP spoofing:** Next.js forwards the client's own
  X-Forwarded-For, so the API trusts only a configured number of proxy hops.
- **ORM deletes failing on foreign keys:** deletes use SQL so the
  database's cascades are the single deletion policy.

## 9. Before real users (open items)

Hosting and managed Postgres with backups and a restore test; an email
provider for verification and password reset; error tracking and alerts;
shared throttling across processes; a privacy notice and a review of the
AI provider's data terms; a larger golden set with measured accuracy.

## 10. Ownership

Mylo was designed and developed from scratch by **Parth Shringarpure**,
co-founder and lead AI engineer. He owns the product direction, the system
architecture, the AI pipeline (garment analysis, product images, colour
fidelity, embeddings and search, the Mylo chat) and the engineering
decisions above.

Parth's background: MSc Computing Science at the University of Glasgow, and
three years at Capgemini as a Senior Analyst (Data & AI), working on data
engineering and then machine learning for insurance-claims fraud detection.

For anything this dossier doesn't cover (team, timelines, availability,
contact), the best route is to ask Parth directly.
