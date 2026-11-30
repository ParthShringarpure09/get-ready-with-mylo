# Garment capture from photos (Phases 3a and 3b)

**Status:** Implemented and tested with a fake analyzer (29 Nov 2026). The real OpenAI call is implemented but must be verified by running `tests/test_openai_live.py` (see below).
**Code:** `apps/api/src/mylo_api/{media,intelligence,jobs,captures}/`, `worker.py`
**Migration:** `apps/api/alembic/versions/8d3f1b6a2c47_media_uploads_and_processing_jobs.py`

## Flow

1. `POST /api/v1/uploads` with a photo. The API validates it, strips metadata, stores it privately, creates a `media_uploads` row and a QUEUED `processing_jobs` row in one transaction, and returns `202` with `upload_id` and `job_id`.
2. The worker (`python -m mylo_api.worker`) claims the job with `FOR UPDATE SKIP LOCKED`. It sends a downscaled copy (longest side 2048 px) to OpenAI and gets back structured output, validated with Pydantic.
3. For each garment found, it saves a crop from the **real photo** and creates a `capture_records` row (`source_type = GARMENT_PHOTO`, `review_status = PENDING`). This is written in the same transaction that marks the job COMPLETED.
4. The user reviews each capture: `confirm` creates a `wardrobe_items` row (`source = PHOTO_CAPTURE`) plus a `garment_assets` row holding the crop (`asset_type = ORIGINAL`), and `reject` marks it REJECTED.

Nothing reaches the wardrobe without the user confirming it.

## Clean product images (Phase 3b)

When a garment is confirmed, a `GARMENT_RECONSTRUCTION` job is queued, unless the garment was flagged `needs_better_photo` or the user's daily image limit (30) is reached. The worker:

1. Builds a prompt from **facts only**: user corrections first, then attributes the analysis marked `observed`. Inferred and unknown details are not given as facts, and the model is told to keep unseen areas plain rather than invent buttons, pockets or logos.
2. Calls the OpenAI Image API (edit endpoint, `gpt-image-2.5-sunburst` by default) with the original photo and the garment crop as references (`input_fidelity="high"` where supported).
3. Stores the PNG as a `garment_assets` row with `asset_type = PROCESSED` and `model_version = "<model>|<prompt version>"`.
4. Runs a **colour-fidelity check** (CIEDE2000, ΔE00) between the generated garment's dominant colour (white studio background removed) and a reference colour. In order of trust:
   - **`user_hex`**: a colour the owner set in their corrections.
   - **`photo_pixels`**: the garment's colour measured from real pixels of the photo crop. First the room's light is estimated from the whole photo and removed (white balance, "shades of grey", p=6). Then the crop's pixels are grouped into 4 colour clusters, and the garment is the cluster nearest the analysis' colour reading. That reading only picks the cluster; the reference value is the cluster's real median pixel.

   The analysis' own hex is never the reference, because it's also a model reading. It's reported alongside as `delta_e_vs_observed_hex`. Status is `pass` if ΔE00 ≤ 10, otherwise `review`. The threshold is provisional until it's calibrated on the golden set.

   **Why (29 Nov 2026):** the first version compared against the analysis' hex and passed a live tie render that looked too peach (ΔE 4.4). That photo has a strong warm cast: the navy jacket's raw pixels are a warm grey (`#464040`). With white balance, the tie measures as a pale greige (`#e3e0dd`), and the same render scores ΔE 12, `review`, which matches what a person sees.
5. Saves a summary on the item at `attributes.reconstruction` (`status`, `asset_id`, `model`, `prompt_version`, `is_generated: true`, `fidelity`).

Generated images are always labelled: `GET /wardrobe/items/{id}/image?variant=generated` returns header `X-Mylo-Image-Kind: generated`. The default `variant=original` returns the crop of the real photo. `POST /wardrobe/items/{id}/reconstruct` regenerates (409 if already queued, 422 for items without a source photo, 429 over the daily limit). If generation fails 3 times, the item shows `reconstruction.status = FAILED` with the error.

Attributes and descriptions are never re-derived from the generated image: the original photo stays the source of truth.

## What the analysis stores, and how honesty is enforced

- Every descriptive attribute has a `basis`: `observed`, `inferred` or `unknown`. Hidden details (for example buttons under a tie) must be `unknown` with a `null` value. The prompt requires this, and the parser forces `null` when the basis is `unknown`.
- There is no numeric confidence (`capture_records.confidence` stays `NULL`), because model-reported confidence is not calibrated.
- `category` must be one of the 28 v1 leaf categories. A test keeps the code's list identical to the database's.
- Items with `visibility` of `partial` or `minimal`, or cut off by the frame, are kept but flagged `needs_better_photo`. `partial` was added after the first live run, where a mostly hidden waistcoat came back as `partial`.
- Prompt v2 (after the first live run, which counted one visible button for both the jacket and the waistcoat): each visible detail belongs to exactly one garment; if that's unclear, mark it `unknown` on both.
- Each found garment has a full `name` and a `short_name` (2–4 words, colour first: "Navy pinstripe blazer"; analysis prompt v5, schema v3). Confirming without a title uses the short name; older captures fall back to `name`.
- Capture responses carry live state for review screens and Mylo: `in_wardrobe` (a confirmed capture's garment still exists), `duplicate_of` (a pending capture looks like an owned garment: same category and colour family, and a similar name or a colour within ΔE 8), and `previously_removed` with `previous` (see below).

## Deleted garments and the same photo again (30 Nov 2026)

Re-uploading a photo reuses its analysis (no second model call). Before this fix, its garments stayed `CONFIRMED` forever, so ones deleted since could only show as "Removed" and could never be added again; their crop file was deleted too, so the card's picture broke.

Now each garment from a photo is in one of three states, decided from the database:

| State | When the photo is sent again |
| --- | --- |
| **Active** (confirmed, item exists) | Reported as already in the wardrobe; never offered twice |
| **Deleted** (confirmed, item gone) | Capture goes back to `PENDING` with `previously_removed: true`, offered back ("Add back") |
| **New** (pending) or **not mine** (rejected) | Unchanged |

- Deleting an item from a photo writes `extracted_fields.removed_item` on its capture: the owner's title, category and corrections. Confirming the reopened capture without new values restores those (`previous` in the API lets the Review page pre-fill them). Garments deleted before this note existed are still offered back, with the photo's own details.
- The crop is re-cut from the kept original photo when missing (`ensure_crop`), for the capture image and on confirm. The deletion policy is unchanged: deleting a garment still deletes its files; the product image is generated again on restore, within the usual limits.
- The similar-garment check still runs on reopened captures, so a garment re-added by hand meanwhile is flagged "You may already have this".
- Tests: `tests/test_capture_flow.py` (`test_deleted_garments_can_be_added_back_from_the_same_photo` and three more); browser: `apps/web/e2e/guide_test.py` step 4.
- In wardrobe items, `attributes.ai` (model output) and `attributes.user` (corrections) are stored separately. `attributes.provenance` records the model, prompt version, schema version, job, upload and capture ids.

## API

| Method | Path | Notes |
| --- | --- | --- |
| POST | `/uploads` | Multipart `file`. JPEG, PNG, WebP or HEIC (iPhone), checked by content. 15 MB / 40 MP limits. Needs `settings.ai_processing_consent = true` on the profile. 20 uploads per user per day. The same photo twice returns the existing job (`duplicate: true`) and reopens its garments that were deleted since. |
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
- Storage is either a private local directory (`MYLO_STORAGE_BACKEND=local`, the default; `MYLO_STORAGE_DIR`, default `apps/api/var/storage`, gitignored), or a private S3-compatible bucket (`MYLO_STORAGE_BACKEND=s3`: AWS S3, Cloudflare R2 or MinIO), written with server-side encryption and no public access. Either way, images are served only through authorised routes with `Cache-Control: private`. A local MinIO setup is in `infra/minio/`.
- OpenAI is called with `store=False`. Users must opt in (`ai_processing_consent`) before any photo is sent. **Before real users:** review OpenAI's current API data-retention terms and decide on zero data retention (decision 8 in the Phase 1 proposal).

## Change-control record (design doc §15)

| # | Entity | Change | Reason | Impact |
| --- | --- | --- | --- | --- |
| 1 | New `media_uploads` | Original photo metadata: `user_id`, `object_key`, `mime_type`, `file_size_bytes`, `checksum`, `width`, `height`. Unique `(user_id, checksum)` and `(id, user_id)`. | `garment_assets` needs a wardrobe item, but a photo exists before any garment is confirmed, and one photo can yield several garments | Additive |
| 2 | New `processing_jobs` | Postgres job queue. Composite FK `(upload_id, user_id)` → `media_uploads`. CHECKs on `status` and `kind`. | Design §10 left the job table undesigned; Postgres queue approved 29 Nov 2026 | Additive. A move to Celery later keeps this table. |
| 3 | `capture_records` usage | `source_type = 'GARMENT_PHOTO'`; `source_reference` = upload id; analysis in `extracted_fields`; `confidence` left NULL | Reuses the approved review entity instead of a draft status on wardrobe items | No schema change. `source_type` still has no CHECK (other capture sources are undefined). |
| 4 | `garment_assets` usage | Confirmed garments get their crop as `asset_type = ORIGINAL` | Real pixels from the user's photo, not AI-generated | No schema change |
| 6 | `processing_jobs` | Added `payload` (JSONB, nullable). `kind` CHECK now also allows `GARMENT_RECONSTRUCTION` (migration `b5e7c9d1f3a2`). | Reconstruction jobs reference a wardrobe item | Additive |
| 7 | `garment_assets` usage | Generated images stored as `asset_type = PROCESSED`, `model_version = "<model>\|<prompt version>"` | Approved asset type for derived images | No schema change |
| 5 | Wardrobe deletion | `DELETE` via SQL so DB cascades apply; asset files are removed from storage after commit | The ORM path tried to null child foreign keys and failed | Bug fix |

## How to run

```bash
cd apps/api
uv run alembic upgrade head
# add to .env:  MYLO_OPENAI_API_KEY=sk-...   (optional: MYLO_OPENAI_VISION_MODEL=...)
uv run python -m uvicorn mylo_api.main:app --reload --port 8001   # terminal 1
uv run python -m mylo_api.worker                                  # terminal 2
```

Live check of the real OpenAI calls. The first costs one analysis; adding `MYLO_RUN_LIVE_IMAGE=1` also generates one product image and saves it to `var/live_reconstruction.png`:

```bash
MYLO_RUN_LIVE_AI=1 MYLO_LIVE_PHOTO=../../openai-garment-intelligence/data/input/formalwear_test.jpeg \
  uv run pytest tests/test_openai_live.py -s
```

## Known limitations

- Analysis was verified live on 29 Nov 2026 (`gpt-5.6-sol`, about 24 s, about 5.2k tokens). **Image reconstruction has not yet been verified live through this code.** Run the live test with `MYLO_RUN_LIVE_IMAGE=1`.
- The fidelity check measures colour only, not pattern spacing, buttons or shape. Visual review is still needed.
- Garment analysis varies between runs: on 29 Nov the waistcoat was found in one run and missing in the next. Measure it with the golden-set evaluation (`eval/golden/`, `python -m mylo_api.evaluation --repeats 3`), which reports recall, precision, category, visibility, colour ΔE, hidden-detail hallucinations and run-to-run stability.
- Bounding boxes from a vision model are approximate, so crops can include neighbouring garments (e.g. a tie over a jacket). SAM 2 masks are a later option.
- The S3 backend is tested against a mocked S3 (moto), not yet against a real bucket. Try it with `infra/minio` before deploying.
- White balance assumes the photo's colours average out to grey. A photo that is almost entirely one strong colour can be over-corrected.
- The daily quota counts uploads, not cost. Token usage is recorded per job in `processing_jobs.result.usage` for cost tracking.
