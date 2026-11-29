# Embeddings, wardrobe search and sample data (Phases 3c and 4)

**Status:** Implemented and tested with stand-in embedders (29 Nov 2026). The real OpenAI text embedder and SigLIP 2 image embedder are implemented but not yet run live. See "Verify live" below.
**Code:** `apps/api/src/mylo_api/intelligence/{embeddings,garment_text}.py`, `jobs/garment_embedding.py`, `search/`, `seed.py`, `seed_data.py`
**Migration:** `apps/api/alembic/versions/c8a4e2f6b9d1_embeddings_vectors.py`

## Models (approved 29 Nov 2026)

| Modality | Model | Dims | Runs | Used for |
| --- | --- | --- | --- | --- |
| TEXT | OpenAI `text-embedding-3-small` | 1536 | OpenAI API | Search by meaning ("something navy for a wedding") |
| IMAGE | SigLIP 2 base, `google/siglip2-base-patch16-224` | 768 | Locally in the worker (PyTorch) | "Items like this one" |

Vectors are L2-normalised and compared by cosine distance. Vectors from different models are never compared: every query filters by `model_name` and `dimensions`.

**Image embeddings are optional per worker.** They need `uv sync --extra ml` (PyTorch and transformers; the model downloads about 400 MB once). Without that, the worker logs a warning and skips image vectors; text embeddings and search still work.

## What gets embedded

- **TEXT:** a deterministic search text built from the title, category, colour, pattern, fabric, construction details, occasions, seasons, formality and descriptions. User corrections win over AI output. AI attributes count only when their basis is `observed` or `inferred`; `unknown` is never included.
- **IMAGE:** the clean reconstruction if its colour check passed, otherwise the crop of the real photo. Items without any image get no IMAGE vector.

A `GARMENT_EMBEDDING` job is queued when a garment is created, edited (title, category or attributes), confirmed from a photo, or gets a new reconstructed image, and for every seeded garment. Only one job per item waits at a time. Each vector stores the SHA-256 of what it was computed from, so unchanged text or images are skipped: re-running is free.

## Search: `POST /api/v1/search`

```json
{"query": "navy jacket for a wedding", "like_item_id": null,
 "filters": {"category_ids": [], "availability_status": ["AVAILABLE"]}, "limit": 20}
```

| Signal | How | Good for |
| --- | --- | --- |
| Structured filters | SQL `WHERE`, applied first | Hard constraints: category, availability |
| Keyword | BM25 over each garment's search text | Exact words and names: "pinstripe", "Breton" |
| Semantic | Cosine over TEXT vectors (query embedded with OpenAI) | Meaning, not wording: "wedding guest" finds formal items |
| Similar | Cosine over the item's IMAGE vector (else TEXT) | "Items like this one" (`like_item_id`) |

Results are fused with Reciprocal Rank Fusion (score = Σ 1/(60 + rank)). Each result lists which signals matched and their raw scores. If OpenAI isn't configured or fails, search falls back to keyword plus filters, sets `semantic_used: false` and explains why in `notes`.

**Isolation:** everything runs inside the caller's own wardrobe. `like_item_id` for someone else's item returns 404.

**No vector index, on purpose.** Searches are always within one user's wardrobe (tens to hundreds of rows), where an exact scan after the owner filter is fast and fully accurate. An ANN index (HNSW) would filter after the index search and could miss items. Revisit if wardrobes reach many thousands of items. Keyword scoring runs in Python for the same reason; move it to a stored `tsvector` column if wardrobes grow.

## Sample wardrobes (Phase 4)

```bash
MYLO_SEED_PASSWORD='a long dev password' uv run python -m mylo_api.seed
uv run python -m mylo_api.worker
```

- Two dev accounts: `dev.alex@example.com` (25 menswear items, smart-casual to formal) and `dev.sam@example.com` (25 womenswear items, casual to formal). Both are fictional, with no photos.
- Repeatable: users are matched by email and garments by `seed_key`, so running it again changes nothing, and editing `seed_data.py` updates items in place. Garments without a seed key (ones you added yourself) are never touched.
- Refuses `MYLO_ENVIRONMENT=production`. There is no hardcoded password; it comes from `MYLO_SEED_PASSWORD` (12+ characters).
- Seeded facts are stored under `attributes.user` (entered data, not AI output), with `provenance.source = "seed"` and `source = SEED`.

## Change-control record (design doc §15)

| # | Entity | Change | Reason | Impact |
| --- | --- | --- | --- | --- |
| 1 | `embeddings` | Added `embedding app.vector` (no fixed dimension), `dimensions`, `source_checksum`; CHECK `ck_embeddings_dimensions_match` (`app.vector_dims(embedding) = dimensions`) | Design §3.7 left the vector column unresolved until the model and dimension were chosen; both approved 29 Nov 2026 | Additive. The vector type is schema-qualified because pgvector lives in `app`. |
| 2 | `embeddings` index | None (see above) | Design §11: "select index strategy after retrieval evaluation" | Exact search |
| 3 | `processing_jobs` | `upload_id` nullable; `kind` CHECK allows `GARMENT_EMBEDDING` | Hand-entered garments have no photo | Composite FK still enforced whenever `upload_id` is set |
| 4 | `wardrobe_items.source` | Seed data uses `SEED` (already approved in Phase 2) | | None |

## Verify live (on your Mac)

```bash
cd apps/api
uv run alembic upgrade head
MYLO_RUN_LIVE_AI=1 MYLO_LIVE_PHOTO=../../openai-garment-intelligence/data/input/formalwear_test.jpeg \
  uv run pytest tests/test_openai_live.py -s -k text_embedding
uv sync --extra ml
MYLO_RUN_LIVE_AI=1 MYLO_RUN_LIVE_ML=1 MYLO_LIVE_PHOTO=../../openai-garment-intelligence/data/input/formalwear_test.jpeg \
  uv run pytest tests/test_openai_live.py -s -k siglip
```

## Known limitations

- Ranking quality is not yet measured. The golden evaluation set (Phase 3b of the plan) should include search queries with expected results.
- There's no cross-modal search (a text query against image vectors). SigLIP supports it, but that would load PyTorch in the API process. Add it once the API runs alongside the ML stack.
- Seed garments have no photos, so they get TEXT vectors only.
