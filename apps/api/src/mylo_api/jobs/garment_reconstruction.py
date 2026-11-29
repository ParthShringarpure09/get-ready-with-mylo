"""Handler for GARMENT_RECONSTRUCTION jobs.

confirmed wardrobe item -> (original photo + garment crop + facts-only
prompt) -> OpenAI image edit -> PNG stored as a PROCESSED garment asset ->
colour fidelity check -> summary saved on the item.

Idempotent: the object key is deterministic per job, and the asset row,
item summary and job completion commit together. A retry after a crash
overwrites the same file and finds or updates the same asset row.
"""

from __future__ import annotations

import hashlib
import io
import logging
import uuid

from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session

from mylo_api.intelligence import fidelity, reconstruction
from mylo_api.intelligence.reconstruction import GarmentImageGenerator, ReconstructionError
from mylo_api.jobs import queue
from mylo_api.jobs.garment_embedding import request_embedding
from mylo_api.media.storage import Storage, generated_key
from mylo_api.models.asset import GarmentAsset
from mylo_api.models.category import Category
from mylo_api.models.job import ProcessingJob
from mylo_api.models.media import MediaUpload
from mylo_api.models.wardrobe import WardrobeItem

log = logging.getLogger(__name__)


def _fail(db: Session, job: ProcessingJob, item_id: uuid.UUID | None, error: str) -> None:
    """Retry or give up; when the job is finally FAILED, say so on the item."""
    queue.mark_failed(db, job, error)
    if job.status == "FAILED" and item_id is not None:
        item = db.scalar(
            select(WardrobeItem).where(
                WardrobeItem.id == item_id, WardrobeItem.user_id == job.user_id
            )
        )
        if item is not None:
            attrs = dict(item.attributes or {})
            attrs["reconstruction"] = {
                **(attrs.get("reconstruction") or {}),
                "status": "FAILED",
                "job_id": str(job.id),
                "error": job.last_error,
            }
            item.attributes = attrs
            db.commit()


def run(
    db: Session, job: ProcessingJob, generator: GarmentImageGenerator, storage: Storage
) -> None:
    try:
        item_id = uuid.UUID((job.payload or {})["wardrobe_item_id"])
    except (KeyError, ValueError, TypeError):
        queue.mark_failed(db, job, "Job payload has no valid wardrobe_item_id.")
        return
    # Owner-scoped load: a job can only touch its own user's item.
    item = db.scalar(
        select(WardrobeItem).where(WardrobeItem.id == item_id, WardrobeItem.user_id == job.user_id)
    )
    if item is None:  # deleted while queued: nothing to do
        queue.mark_completed(db, job, {"skipped": "wardrobe item no longer exists"})
        db.commit()
        return

    upload = db.get(MediaUpload, job.upload_id)
    crop_key = db.scalar(
        select(GarmentAsset.object_key)
        .where(GarmentAsset.wardrobe_item_id == item.id, GarmentAsset.asset_type == "ORIGINAL")
        .order_by(GarmentAsset.created_at)
        .limit(1)
    )
    if upload is None or upload.user_id != job.user_id or crop_key is None:
        _fail(db, job, item.id, "Source photo or garment crop not found.")
        return

    attrs = item.attributes or {}
    ai, user = attrs.get("ai") or {}, attrs.get("user") or {}
    category = db.scalar(select(Category.name).where(Category.id == item.category_id)) or "garment"
    prompt = reconstruction.build_prompt(item.title, category, ai, user)

    try:
        photo, crop = storage.get(upload.object_key), storage.get(crop_key)
        outcome = generator.generate(photo, crop, prompt)
        with Image.open(io.BytesIO(outcome.image)) as img:  # must decode as an image
            width, height = img.size
        report = fidelity.colour_fidelity(
            outcome.image,
            crop,
            user_hex=reconstruction.user_hex(user),
            observed_hex=reconstruction.observed_hex(ai),
            photo=photo,
        )
    except ReconstructionError as exc:
        _fail(db, job, item.id, str(exc))
        return
    except Exception as exc:  # noqa: BLE001 - never crash the worker loop
        log.exception("reconstruction crashed", extra={"job_id": str(job.id)})
        _fail(db, job, item.id, f"Reconstruction error: {type(exc).__name__}")
        return

    key = generated_key(job.user_id, job.id)
    try:
        storage.put(key, outcome.image)
        asset = db.scalar(select(GarmentAsset).where(GarmentAsset.object_key == key))
        if asset is None:
            asset = GarmentAsset(wardrobe_item_id=item.id, object_key=key)
            db.add(asset)
        asset.asset_type = "PROCESSED"  # AI-generated derivative, not a photograph
        asset.dimensions = {"width": width, "height": height}
        asset.checksum = hashlib.sha256(outcome.image).hexdigest()
        asset.processing_status = "COMPLETED"
        asset.model_version = f"{outcome.model}|{outcome.prompt_version}"
        asset.mime_type = "image/png"
        asset.file_size_bytes = len(outcome.image)
        db.flush()

        summary = {
            "status": "COMPLETED",
            "job_id": str(job.id),
            "asset_id": str(asset.id),
            "is_generated": True,
            "model": outcome.model,
            "prompt_version": outcome.prompt_version,
            "fidelity": report.as_dict(),
        }
        item.attributes = {**attrs, "reconstruction": summary}
        request_embedding(db, user_id=job.user_id, item_id=item.id, upload_id=job.upload_id)
        queue.mark_completed(db, job, summary)
        db.commit()
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        log.exception("saving reconstruction failed", extra={"job_id": str(job.id)})
        _fail(db, job, item_id, f"Saving reconstruction failed: {type(exc).__name__}")
