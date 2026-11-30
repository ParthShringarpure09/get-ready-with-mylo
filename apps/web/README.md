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

Mylo is the main way to manage the wardrobe: a compact chat that floats on the
right of every page except the homepage (which has the guide) (avatar, "Online", message box at the bottom). It opens
from the corner, from the search button in the top bar, or with ⌘K / Ctrl+K, and
keeps the conversation (for the browser session) when it's closed.

| Path | What it does |
| --- | --- |
| `/login` | Sign in or create an account (Mylo on the card); lands on the homepage |
| `/` | Homepage: Mylo (animated) says hello, four feature cards, then a live preview of your wardrobe (real count, first garments) and short sections for Stylist, Travel and News. Its chat is the **guide** (about Mylo, with a "For employers" mode), not the wardrobe chat: see `docs/architecture/guide.md` |
| `/stylist` | Personal Stylist: full-page chat with Mylo, outfit cards built from your own wardrobe, Save / Swap / Another look, Saved outfits, Style rules (see `docs/architecture/stylist.md`) |
| `/travel`, `/news` | What each section will do, marked "Coming soon" (no invented trips or headlines) |
| `/wardrobe` | The garment grid (the generated product image whenever one exists, else your photo, else a drawing for basics and receipts, else a colour swatch); filter by category, colour and availability. Top right: **Add by hand**, **Add basics**, **Add photo** |
| `/wardrobe/[id]` | Your photo or the generated image (labelled); rename; availability; regenerate; delete |
| `/review` | Full-page review, for editing a found garment's name and category in detail |
| `/account` | Your name (Mylo uses it to say hello); download all your data (zip); delete your account |

**Add photo** opens a small pop-up: choose or drop up to 10 photos, then
submit. The pop-up closes at once; uploading and analysis carry on in the
background and Mylo reports in the chat: "I've received your photos!",
progress per photo (with the reason if one fails), then "I found two garments
in your photo. Are both yours?" with a card per garment (picture, short name,
category, Add / Not mine, and "you may already have this" when a similar
garment is in the wardrobe). Statuses come from the API: a garment shows as
added only once it's saved, and as removed if it's later deleted.

**Add basics** opens a pop-up of everyday pieces with short names (White shirt,
Blue jeans, Hoodie) and colour dots, a Men / Women / Mix switch (remembered on
the profile) and "Pick a starter set".

**In the chat**, besides questions ("Do I own a black shirt?", "How many
trousers do I have?", "Find my winter clothes"), Mylo can change a garment's
name, colour, category or availability (saved, then read back before he
answers) and offer to remove garments (only after you tap Remove; then he
checks they're gone). Quick actions under the conversation: Add photos, Add
receipt (Mylo reads the clothes off a receipt; nothing is kept), Review.

**One source of truth:** any change (pop-up, chat, garment page) fires a
"wardrobe changed" signal; the grid and every garment the conversation shows
re-read from the API, so a deleted garment can't linger as "Added".

Navigation: a floating top bar on every page (logo; Home, Wardrobe, Stylist,
Travel, Fashion News; search with Mylo, notifications, account menu). On
phones: Home, Wardrobe, + (add photos), Mylo, You.
No AI model or provider names appear in the app.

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
uv run --project ../api --with playwright python e2e/mylo_test.py    # pop-ups and Mylo
uv run --project ../api --with playwright python e2e/smoke_test.py   # the full pages, export, delete
uv run --project ../api --with playwright python e2e/guide_test.py   # homepage guide, employer mode, adding back deleted garments
uv run --project ../api --with playwright python e2e/stylist_test.py # Personal Stylist acceptance cases
```

Screenshots go to `e2e/screenshots/`. The first run may need
`uv run --project ../api --with playwright playwright install chromium`.

## Design

Warm ivory and champagne (Geist, soft translucent cards, ink buttons; Caveat
for the one handwritten note on the homepage), with one accent:
Mylo's warm-to-violet gradient, used only for Mylo himself, the Ask box and a
thin light that slowly circles the four action buttons (static when the system
asks for reduced motion). Garments added without a photo get flat drawings in
their own colour.

The homepage Mylo is four transparent layers on one canvas (`public/home/`:
body, head, head with eyes closed, waving hand) so the hand waves at the wrist
and the head moves at the neck. He rises in and waves, then breathes, sways
and blinks; hovering a card or the main button makes him tilt his head and
think, then he returns to idle (`src/components/home/`). Reduced motion turns
all of it off. The rail and plants are cut from the reference design.

## Known limitations

- No outfit (Mylo styling) screens yet.
- Client-side rendering throughout; the API enforces all access rules.
- Pages poll for job progress every 2 s (upload) or 4 s (image generation);
  no live push.
