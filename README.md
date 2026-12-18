<div align="center">

# Get Ready With Mylo

**An AI wardrobe and personal stylist that only dresses you in clothes you actually own.**

Photograph your clothes and Mylo catalogues them: what each garment is, its colour, fabric and details, and what it couldn't see.
Then name an occasion and a tool-using stylist agent builds outfits from your wardrobe, checks the weather and your rules, and shows each look on a mannequin.

[![CI](https://github.com/ParthShringarpure09/get-ready-with-mylo/actions/workflows/ci.yml/badge.svg)](https://github.com/ParthShringarpure09/get-ready-with-mylo/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-pgvector-4169E1?logo=postgresql&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-16-000000?logo=nextdotjs&logoColor=white)
![OpenAI](https://img.shields.io/badge/OpenAI-Responses%20API-412991?logo=openai&logoColor=white)

<img src="docs/screenshots/home.webp" alt="Mylo's homepage with the animated character and the guide chat" width="900">

</div>

## The Personal Stylist

<p align="center">
  <img src="docs/screenshots/stylist-demo.gif" alt="Asking Mylo for a girls' night outfit: live status lines while the agent works, three looks in tabs, each on a mannequin, the coat taken off and put back" width="860">
</p>

You say where you're going. Mylo, a **tool-using agent**, reads your style rules, looks up the venue and the forecast, searches your wardrobe slot by slot from more than one angle, builds up to three genuinely different looks, and runs each one through an outfit checker. Every tool call appears in the chat as it happens ("Checking the Glasgow weather…"). The server then validates every look again: an outfit that isn't complete, isn't yours, or breaks your rules or the weather never reaches the screen.

## Adding clothes from a photo

<p align="center">
  <img src="docs/screenshots/wardrobe-demo.gif" alt="Adding a photo from the computer: Mylo finds a pinstripe suit jacket and a tie, both are added, and the jacket's page shows a clean product image beside the original photo" width="860">
</p>

Choose a photo from your computer and close the window if you like: the work runs as a background job and Mylo reports back in the chat. A vision model turns the photo into structured garments, each attribute labelled *seen in photo*, *Mylo's guess* or *not visible*, and nothing joins the wardrobe until you say it's yours. Each garment then gets a clean product image generated from the photo, checked for colour against white-balanced pixels of the real photo before it is shown. Your own photo is always one tap away.

## Highlights for AI engineers

| | What | Why it's interesting |
| --- | --- | --- |
| **Agent with a verifier** | The stylist is an LLM agent with nine user-scoped tools (wardrobe search, weather, venue, saved looks, outfit checker…) and a structured final answer. A deterministic validator reviews every look; failures go back to the agent once, then are dropped. | The model proposes, code decides. Hallucinated or foreign garment ids are impossible to show, and the rules (heel height, covered arms, weather) are guaranteed, not hoped for. |
| **Honest vision extraction** | Photos become structured garments via Structured Outputs. Every attribute carries a `basis`: *observed*, *inferred* or *unknown*; hidden details must be unknown with no value (the parser enforces it). | No uncalibrated confidence numbers. The review screen shows exactly what was seen and what was guessed. |
| **Generated images with a fidelity check** | Clean product images are generated from the photo, then their colour is compared (CIEDE2000) with a reference measured from **white-balanced real pixels**, not the model's own colour reading. | Catches colour drift that a self-referential check passed: a render that looked too peach scored ΔE 4.4 against the model's reading and ΔE 12 against measured pixels. |
| **Hybrid search** | Structured filters, BM25 keywords and pgvector cosine similarity (OpenAI text embeddings; optional SigLIP 2 image embeddings) fused with Reciprocal Rank Fusion. Degrades to keywords if embeddings fail. | No ANN index on purpose: search is always within one user's wardrobe, where an exact scan is fast and never misses. |
| **LLM chat that can act safely** | The wardrobe chat has five tools. Edits are read back and only the stored result is reported; removals need a tap; replies can only show garment ids the tools returned that turn. | Tool use with guarantees, not just tool use. |
| **Privacy by schema** | Receipt reading has no output fields for names, addresses, card or order numbers, so they can't come back. EXIF/GPS stripped, `store=False` on every call, full export and hard deletion. | Privacy enforced by types and tests, not prompt wording. |
| **Cost control** | Every paid call is reserved on a spending ledger **before** it runs (Postgres advisory lock), under a monthly cap and per-user daily limits. | AI features that can't run up a bill. |
| **Testable AI** | Every provider sits behind a Python `Protocol`. 330+ backend tests run against real Postgres with fakes (no network, no key); a rule-based stand-in agent drives the stylist's real tools; opt-in live tests call the real models. A golden-set harness measures extraction recall, precision, colour ΔE and run-to-run stability. | The pipeline around the model is tested for real, and model quality is measured rather than eyeballed. |

## Screenshots

### From a real photo (live run with the OpenAI models)

<p align="center">
  <img src="docs/screenshots/photo-vs-generated.webp" alt="Left: a phone photo of a navy Adidas sweatshirt on a bed. Right: the clean product image Mylo generated from it" width="760"><br>
  <sub><b>Your photo → a clean product image.</b> Generated from the photo with the facts the analysis observed, then checked for colour against white-balanced pixels of the real photo before it is shown (this one passed: "Its colour matches your photo"). Always labelled as generated; the original photo stays one tap away.</sub>
</p>

<p align="center">
  <img src="docs/screenshots/garment-live.webp" alt="The garment page: name, category, description and attributes each labelled seen in photo" width="900"><br>
  <sub><b>The structured garment.</b> Every attribute carries where it came from: <i>seen in photo</i>, <i>Mylo's guess</i> (inferred, e.g. fit and formality) or <i>not visible</i>. Even the description notes that the lower edge was outside the frame.</sub>
</p>

### The app

<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/stylist.webp" alt="Three looks in tabs, the first on a mannequin beside its pieces"><br><sub><b>Stylist:</b> up to three looks, each on a mannequin made of your own garments, with why it works and tips. Swap any piece; only swaps that keep the outfit valid are offered.</sub></td>
    <td width="50%"><img src="docs/screenshots/capture-review.webp" alt="Review of a garment found in a photo, attributes labelled seen in photo, Mylo's guess or not visible"><br><sub><b>Photo to garments:</b> each attribute is labelled <i>seen in photo</i>, <i>Mylo's guess</i> or <i>not visible</i>. Nothing enters the wardrobe until you confirm it.</sub></td>
  </tr>
  <tr>
    <td><img src="docs/screenshots/capture-chat.webp" alt="Mylo chat after a photo upload, listing the garments it found"><br><sub><b>Add clothes by talking to Mylo:</b> drop in a photo; analysis runs in a background job and Mylo comes back with what it found.</sub></td>
    <td><img src="docs/screenshots/ask-mylo.webp" alt="Asking Mylo whether I own a white T-shirt, answered with a garment card"><br><sub><b>Wardrobe chat:</b> questions, edits and removals through tools scoped to your account.</sub></td>
  </tr>
  <tr>
    <td><img src="docs/screenshots/wardrobe.webp" alt="Wardrobe grid with category and colour filters"><br><sub><b>Wardrobe:</b> filters by category, colour family and availability. Everyday basics can be ticked instead of photographed.</sub></td>
    <td><img src="docs/screenshots/employers.webp" alt="The homepage guide in For employers mode explaining the stylist agent"><br><sub><b>For employers:</b> a guide chat grounded in a project dossier that a test keeps in sync with the code.</sub></td>
  </tr>
</table>

<p align="center"><img src="docs/screenshots/mobile.webp" alt="The stylist and the wardrobe on a phone" width="560"><br><sub>Responsive down to phones.</sub></p>

<sub>The two sweatshirt images above are from a live run with the OpenAI models. The other screenshots and the two demos use a fictional demo account; so that they can be reproduced without an API key, their AI steps run on the project's built-in stand-in models, which implement the same interfaces as the OpenAI providers.</sub>

## Architecture

A **modular monolith**: one PostgreSQL database, one FastAPI backend, one background worker, one Next.js app. No premature microservices; the job queue is a Postgres table.

```mermaid
flowchart LR
    B([Browser]) --> W["Next.js 16 web app<br/>(React 19, TypeScript)"]
    W -- "/api/* same-origin proxy" --> A["FastAPI API<br/>auth · wardrobe · search · chat"]
    A -- "SSE: live stylist progress" --> W
    A --> DB[("PostgreSQL + pgvector<br/>app schema · job queue · spend ledger")]
    WK["Worker<br/>photo analysis · product images<br/>embeddings · stylist turns"] -- "claims jobs<br/>(SKIP LOCKED)" --> DB
    A --> ST[("Object storage<br/>local or S3")]
    WK --> ST
    WK --> OAI["OpenAI<br/>vision · images · embeddings · agent"]
    WK --> GEO["OpenStreetMap · Open-Meteo"]
```

How one stylist reply is produced:

```mermaid
sequenceDiagram
    autonumber
    actor U as User
    participant API as API
    participant J as Worker (STYLING_TURN job)
    participant M as Agent (LLM)
    participant T as Tools (scoped to the user)
    participant V as Validator
    U->>API: "Date at Wonderbar tonight at 9pm"
    API->>J: enqueue (cost reserved on the ledger)
    J->>M: chat history + context (looks on screen, facts so far)
    loop up to 10 tool rounds
        M->>T: style profile · search wardrobe · weather · check outfit …
        T-->>M: JSON results
        T-->>U: status line over SSE
    end
    M->>J: structured answer: message + up to 3 looks
    J->>V: validate every look
    V-->>M: problems, if any (one review round)
    J-->>U: message + valid looks only
```

More detail, including the change records behind each design decision:

| Area | Notes |
| --- | --- |
| Personal Stylist (agent, tools, validator, mannequin) | [docs/architecture/stylist.md](docs/architecture/stylist.md) |
| Photo capture, product images, colour fidelity | [docs/architecture/garment-capture.md](docs/architecture/garment-capture.md) |
| Embeddings and hybrid search | [docs/architecture/search.md](docs/architecture/search.md) |
| Wardrobe chat (tool calling) | [docs/architecture/assistant.md](docs/architecture/assistant.md) |
| Homepage guide and employer mode | [docs/architecture/guide.md](docs/architecture/guide.md) |
| Receipts (privacy by schema) | [docs/architecture/receipts.md](docs/architecture/receipts.md) |
| Auth, sessions, user isolation | [docs/architecture/auth.md](docs/architecture/auth.md) |
| Operations: spend cap, export, deletion, CI, containers | [docs/architecture/operations.md](docs/architecture/operations.md) |
| Database design (20 approved entities) | [docs/architecture/database-design.md](docs/architecture/database-design.md) |

## Tech stack

| Layer | Technology |
| --- | --- |
| Frontend | Next.js 16 (App Router), React 19, TypeScript, Framer Motion, hand-written CSS with design tokens |
| Backend | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic, psycopg 3, uv |
| Data | PostgreSQL with pgvector, all tables in an `app` schema with separate admin, migrator and app roles |
| AI | OpenAI Responses API with Structured Outputs and tool calling; Image API; `text-embedding-3-small`; optional SigLIP 2 image embeddings (PyTorch); models configurable per task |
| Vision and colour | Pillow (plus HEIC), NumPy, CIEDE2000, white balance and k-means colour clustering |
| Background work | Postgres job queue (`SKIP LOCKED`), retries with backoff, idempotent results |
| Testing | pytest against real Postgres, Playwright browser tests, Ruff, TypeScript checks |
| Delivery | Docker images (non-root), Docker Compose stack, GitHub Actions (lint, tests, `pip-audit`, `npm audit`, image builds) |

## Run it

**The whole app in containers** (database, migrations, API, worker, web), configured as in production:

```bash
mkdir -p secrets
for name in mylo_admin_password mylo_app_password mylo_migrator_password; do
  openssl rand -base64 32 > "secrets/$name"
done
printf '%s' "$OPENAI_API_KEY" > secrets/openai_api_key
docker compose -f infra/stack/docker-compose.yml up --build -d
open http://localhost:3000
```

**For development**, run Postgres in Docker and the API, worker and web app locally. You can click through the whole app **without an OpenAI key** using the stand-in API and worker (`apps/api/scripts/fake_api.py`, `fake_worker.py`). Step-by-step setup, tests and troubleshooting: [docs/development.md](docs/development.md).

## Testing and quality

```bash
cd apps/api && uv run pytest                       # 330+ tests, real Postgres, fake AI providers
cd apps/api && uv run ruff check src tests          # lint
cd apps/web && npm run typecheck && npm run build    # types and production build
cd apps/web && uv run --project ../api --with playwright python e2e/stylist_test.py   # browser journeys
```

- **User isolation is tested on every route automatically:** the route list is read from the OpenAPI schema, so a new endpoint can't skip the check.
- **The stylist is tested end to end:** a rule-based stand-in agent drives the real tools, the review round and the validator, including a model that slips in a garment from nowhere and refuses to fix it.
- **The employer-mode dossier is tested against the code**: model names, limits, schema versions and migration counts must match.
- **Live tests** (`tests/test_*_live.py`) call the real models when a key is present; CI skips them.

## Project status

A working prototype in active development. It has not yet launched to real users.

| Built | Next |
| --- | --- |
| Accounts, wardrobe, photo capture with review, product images with colour checks, basics, receipts, hybrid search, wardrobe chat, homepage guide, **Personal Stylist agent with mannequin view**, saved outfits, data export and deletion, spend cap, CI, containers | Tuning the stylist on live runs with real wardrobes; a larger golden set with published accuracy figures; Travel Suitcase (packing lists); Fashion News; hosting with managed Postgres and backups; email verification and password reset |

## Repository layout

```text
apps/
  api/                FastAPI backend (mylo_api): auth, wardrobe, captures, intelligence,
                      jobs, search, assistant, guide, stylist, receipts, evaluation
  web/                Next.js web app (pages, components, Playwright tests in e2e/)
docs/
  architecture/       Design notes and change records for each feature
  development.md      Local setup, tests and troubleshooting
  screenshots/        Images used in this README
eval/golden/          Labels for the golden-set evaluation (photos stay local)
infra/
  postgres/           PostgreSQL + pgvector for development
  stack/              The whole app in containers, configured as in production
  minio/              Optional local S3-compatible storage
.github/workflows/    CI
```

## Author

Designed and built by **Parth Shringarpure** ([@ParthShringarpure09](https://github.com/ParthShringarpure09)): product direction, system architecture, the AI pipeline (garment analysis, product images and colour fidelity, embeddings and search, the chats and the stylist agent) and the engineering decisions documented here.

MSc Computing Science, University of Glasgow. Previously Senior Analyst (Data & AI) at Capgemini, working on data engineering and machine learning for insurance-claims fraud detection.

<sub>© 2026 Parth Shringarpure. All rights reserved.</sub>
