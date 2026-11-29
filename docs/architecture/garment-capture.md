# Garment capture from photos (Phase 3a)

**Status:** Implemented and tested with a fake analyzer (29 Nov 2026). The real OpenAI call is implemented but must be verified by running `tests/test_openai_live.py` (see below).
**Code:** `apps/api/src/mylo_api/{media,intelligence,jobs,captures}/`, `worker.py`
**Migration:** `apps/api/alembic/versions/8d3f1b6a2c47_media_uploads_and_processing_jobs.py`

## Flow

1. `POST /api/v1/uploads` with a photo. The API validates it, strips metadata, stores it privately, creates a `media_uploads` row and a QUEUED `processing_jobs` row in one transaction, and returns `202` with `upload_id` and `job_id`.
2. The worker (`python -m mylo_api.worker`) claims the job with `FOR UPDATE SKIP LOCKED`. It sends a downscaled copy (longest side 2048 px) to OpenAI and gets back structured output, validated with Pydantic.
3. For each garment found, it saves a crop from the **real photo** and creates a `capture_records` row (`source_type = GARMENT_PHOTO`, `review_status = PENDING`). This is written in the same transaction that marks the job COMPLETED.
4. The user reviews each capture: `confirm` creates a `wardrobe_items` row (`source = PHOTO_CAPTURE`) plus a `garment_assets` row holding the crop (`asset_type = ORIGINAL`), and `reject` marks it REJECTED.

Nothing reaches the wardrobe without the user confirming it.

## What the analysis stores, and how honesty is enforced

- Every descriptive attribute has a `basis`: `observed`, `inferred` or `unknown`. Hidden details (for example buttons under a tie) must be `unknown` with a `null` value. The prompt requires this, and the parser forces `null` when the basis is `unknown`.
- There is no numeric confidence (`capture_records.confidence` stays `NULL`), because model-reported confidence is not calibrated.
- `category` must be one of the 28 v1 leaf categories. A test keeps the code's list identical to the database's.
- Items with `visibility = minimal`, or cut off by the frame, are kept but flagged `needs_better_photo`.
- In wardrobe items, `attributes.ai` (model output) and `attributes.user` (corrections) are stored separately. `attributes.provenance` records the model, prompt version, schema version, job, upload and capture ids.

## API

| Method | Path | Notes |
| --- | --- | --- |
| POST | `/uploads` | Multipart `file`. JPEG, PNG or WebP, checked by content. 15 MB / 40 MP limits. Needs `settings.ai_processing_consent = true` on the profile. 20 uploads per user per day. The same photo twice returns the existing job (`duplicate: true`). |
| GET | `/uploads/{id}/image` | The stored original (metadata stripped) |
| GET | `/jobs/{id}` | `status`, `attempts`, `last_error`, `capture_record_ids` |
| GET | `/captures` | Filters: `review_status`, `upload_id` |
| GET | `/captures/{id}` | Garment analysis, provenance, `needs_better_photo` |
| GET | `/captures/{id}/image` | The garment's crop |
| POST | `/captures/{id}/confirm` | Optional `category_id` (leaf), `title`, `corrections`. Returns the new wardrobe item. 409 if already reviewed. |
| POST | `/captures/{id}/reject` | 409 if already reviewed |
| GET | `/wardrobe/items/{id}/image` | The item's crop |

Another user's uploads, jobs, captures and images all return 404.

## Jobs and failure handling

- Statuses follow design §10: `QUEUED → PROCESSING → COMPLETED | FAILED` (`PENDING` is reserved).
- Up to 3 attempts, with backoff of 30 s, then 60 s. The error is stored in `last_error`; it never contains image data or secrets.
- A job stuck in PROCESSING for over 10 minutes (crashed worker) is reclaimed.
- Retries are idempotent: crop keys are deterministic per job, and results commit together with the job's completion.

## Privacy

- Photos are re-encoded on upload, which removes all EXIF data including GPS location. Orientation is applied first.
- Storage is a private local directory (`MYLO_STORAGE_DIR`, default `apps/api/var/storage`, gitignored). Images are served only through authorised routes with `Cache-Control: private`.
- OpenAI is called with `store=False`. Users must opt in (`ai_processing_consent`) before any photo is sent. **Before real users:** review OpenAI's current API data-retention terms and decide on zero data retention (decision 8 in the Phase 1 proposal).

## Change-control record (design doc §15)

| # | Entity | Change | Reason | Impact |
| --- | --- | --- | --- | --- |
| 1 | New `media_uploads` | Original photo metadata: `user_id`, `object_key`, `mime_type`, `file_size_bytes`, `checksum`, `width`, `height`. Unique `(user_id, checksum)` and `(id, user_id)`. | `garment_assets` needs a wardrobe item, but a photo exists before any garment is confirmed, and one photo can yield several garments | Additive |
| 2 | New `processing_jobs` | Postgres job queue. Composite FK `(upload_id, user_id)` → `media_uploads`. CHECKs on `status` and `kind`. | Design §10 left the job table undesigned; Postgres queue approved 29 Nov 2026 | Additive. A move to Celery later keeps this table. |
| 3 | `capture_records` usage | `source_type = 'GARMENT_PHOTO'`; `source_reference` = upload id; analysis in `extracted_fields`; `confidence` left NULL | Reuses the approved review entity instead of a draft status on wardrobe items | No schema change. `source_type` still has no CHECK (other capture sources are undefined). |
| 4 | `garment_assets` usage | Confirmed garments get their crop as `asset_type = ORIGINAL` | Real pixels from the user's photo, not AI-generated | No schema change |
| 5 | Wardrobe deletion | `DELETE` via SQL so DB cascades apply; asset files are removed from storage after commit | The ORM path tried to null child foreign keys and failed | Bug fix |

## How to run

```bash
cd apps/api
uv run alembic upgrade head
# add to .env:  MYLO_OPENAI_API_KEY=sk-...   (optional: MYLO_OPENAI_VISION_MODEL=...)
uv run python -m uvicorn mylo_api.main:app --reload --port 8001   # terminal 1
uv run python -m mylo_api.worker                                  # terminal 2
```

Live check of the real OpenAI call (costs one analysis):

```bash
MYLO_RUN_LIVE_AI=1 MYLO_LIVE_PHOTO=../../openai-garment-intelligence/data/input/formalwear_test.jpeg \
  uv run pytest tests/test_openai_live.py -s
```

## Known limitations

- **Not verified against the real OpenAI API from the development environment.** Run the live test above. The default model `gpt-5.6` comes from the experiment script; set `MYLO_OPENAI_VISION_MODEL` if your account uses another model.
- Bounding boxes from a vision model are approximate, so crops can include neighbouring garments (e.g. a tie over a jacket). Phase 3b adds clean reconstructed images; SAM 2 masks are a later option.
- Storage is local-filesystem only. An S3/MinIO backend is needed before deployment.
- The daily quota counts uploads, not cost. Token usage is recorded per job in `processing_jobs.result.usage` for cost tracking.
- HEIC photos (the iPhone default) are not accepted yet. Users must export as JPEG, or we add `pillow-heif`.
