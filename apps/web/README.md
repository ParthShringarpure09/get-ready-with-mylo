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
| `/login` | Sign in or create an account (Mylo on the card) |
| `/home` | **The main screen: Mylo.** Ask about your wardrobe, or use the four actions, which run inside the conversation: **Add photo** (consent once, upload, Mylo lists the garments found, add or discard each), **Add receipt** (Mylo reads the clothes off a receipt photo or screenshot; tick and add; the receipt isn't kept), **Basic wardrobe** (a Men / Women / Mix starter set to tick), **Review** (anything waiting from earlier photos). Each card ends with the next useful step. Typing "add photo", "review" or "basics" runs the action. The conversation lasts for the browser session |
| `/wardrobe` | Grid of garments (generated image when its colour check passed, else your photo, else a drawing for basics and receipts, else a colour swatch); filter by category, colour and availability; add by hand |
| `/wardrobe/[id]` | Your photo or the generated image (always labelled, with the colour check); rename; availability; regenerate; delete |
| `/basics` | The full basic wardrobe: every piece and colour, Men / Women / Mix (remembered on your profile), starter set |
| `/upload`, `/review` | Full-page versions of Add photo and Review, for editing names and categories in detail |
| `/account` | Your name (Mylo uses it to say hello); download all your data (zip); delete your account |
| Every other page | Mylo in the bottom-right corner opens the same conversation as a pop-up (⌘K / Ctrl+K) |

Navigation: the sidebar has Home and Wardrobe, plus a "Coming soon" section for
features to come (Outfits). On phones: Home, Wardrobe, + (add photo), Review, You.

## Test without spending on OpenAI

Two development scripts in `apps/api/scripts/` stand in for OpenAI:
`fake_worker.py` (photo analysis: a fixed formalwear example) and `fake_api.py`
(the API with rule-based Mylo answers and a fixed Uniqlo receipt). Run them
instead of the real worker and API:

```bash
cd apps/api && uv run python scripts/fake_api.py        # port 8001
cd apps/api && uv run python scripts/fake_worker.py
cd apps/web && npm run dev
```

Then, from `apps/web`:

```bash
export MYLO_E2E_PHOTO=../../openai-garment-intelligence/data/input/formalwear_test.jpeg
uv run --project ../api --with playwright python e2e/home_test.py    # Home and Mylo's actions
uv run --project ../api --with playwright python e2e/smoke_test.py   # the full pages, export, delete
```

Screenshots go to `e2e/screenshots/`. The first run may need
`uv run --project ../api --with playwright playwright install chromium`.

## Design

Neutral and quiet (Geist, near-white surfaces, ink buttons) with one accent:
Mylo's warm-to-violet gradient, used only for Mylo himself, the Ask box and a
thin light that slowly circles the four action buttons (static when the system
asks for reduced motion). Garments added without a photo get flat drawings in
their own colour.

## Known limitations

- No outfit (Mylo styling) screens yet.
- Client-side rendering throughout; the API enforces all access rules.
- Pages poll for job progress every 2 s (upload) or 4 s (image generation);
  no live push.
