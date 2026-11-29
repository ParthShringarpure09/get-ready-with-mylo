# mylo-web

Basic web UI for garment intelligence: sign in, add a photo, review what was
found, browse and edit the wardrobe, and search it. Next.js 16 (App Router)
+ TypeScript, plain CSS, no UI framework.

## Run (development)

Three processes, each in its own terminal:

```bash
# 1. API (apps/api), with MYLO_COOKIE_SECURE=false in apps/api/.env for plain http
cd apps/api && uv run python -m uvicorn mylo_api.main:app --reload --port 8001

# 2. Worker (apps/api): photo analysis, product images, embeddings
cd apps/api && uv run python -m mylo_api.worker

# 3. Web (apps/web)
cd apps/web && npm install && npm run dev
```

Open http://localhost:3000. Create an account, or use a seeded one
(`dev.alex@example.com`; see `apps/api/README.md`).

The browser only talks to the web app: `/api/*` is proxied to the API
(`MYLO_API_URL`, default `http://127.0.0.1:8001`), so the session cookie is
first-party and no CORS setup is needed.

## Screens

| Path | What it does |
| --- | --- |
| `/login` | Sign in or create an account |
| `/upload` | Choose a photo (JPEG, PNG, WebP, HEIC); agree to OpenAI processing once; live progress while the worker analyses it |
| `/review` | Each garment found: crop from your photo, editable name and category, details labelled *seen in photo* or *AI guess*, warning when mostly hidden; add to wardrobe or discard |
| `/wardrobe` | Grid of garments (clean generated image when its colour check passed, else your photo, else a colour swatch); filter by category and availability; add a garment by hand |
| `/wardrobe/[id]` | Switch between your photo and the generated image (always labelled as generated, with the colour-check result); rename; change availability; regenerate the image; delete |
| `/search` | Describe what you want; results say whether they matched on words, meaning or looks; "More like this" |
| Every page | **Ask Mylo** (bottom right): chat about what's in your wardrobe; answers show the garments as cards. Outfit ideas are not part of it yet |
| `/account` | Download all your data (zip); delete your account (password + confirmation). Open it from your email address in the top bar |

## Test without spending on OpenAI

`apps/api/scripts/fake_worker.py` runs the worker with stand-in AI (a fixed
formalwear example, no network). With the API, the fake worker and the web
app running:

```bash
cd apps/web
MYLO_E2E_PHOTO=../../openai-garment-intelligence/data/input/formalwear_test.jpeg \
  uv run --project ../api --with playwright python e2e/smoke_test.py
```

It signs up, uploads, reviews, confirms and discards garments, opens the
wardrobe and an item, changes availability, searches, checks a phone-sized
layout, downloads the data export and deletes the account, saving screenshots
to `e2e/screenshots/`. The first run
may need `uv run --project ../api --with playwright playwright install chromium`.

## Design

A tailor's workroom: suit-cloth navy text on chalk-white, and one accent, the
tape-measure rule under the header. Avenir Next (built into macOS) with
system fallbacks; nothing is downloaded at build time.

## Known limitations

- Basic by design: no outfit (Milo stylist) screens yet.
- Client-side rendering throughout; the API enforces all access rules.
- Pages poll for job progress every 2 s (upload) or 4 s (image generation);
  no live push.
