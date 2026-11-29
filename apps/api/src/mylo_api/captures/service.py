"""Uploads, jobs and capture review. Every function is scoped to an owner id.

Flow: upload photo -> job analyses it -> one capture record per garment
(PENDING) -> the user confirms (creates a wardrobe item, source PHOTO_CAPTURE,
with the garment's crop as its ORIGINAL asset) or rejects it.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from mylo_api.config import get_settings
from mylo_api.core.errors import ApiError, not_found
from mylo_api.jobs import queue
from mylo_api.jobs.garment_photo import SOURCE_TYPE
from mylo_api.media import images
from mylo_api.media.storage import Storage, upload_key
from mylo_api.models.asset import GarmentAsset
from mylo_api.models.capture import CaptureRecord
from mylo_api.models.category import Category
from mylo_api.models.job import ProcessingJob
from mylo_api.models.media import MediaUpload
from mylo_api.models.profile import UserProfile
from mylo_api.models.wardrobe import WardrobeItem
from mylo_api.wardrobe.service import require_leaf_category

JOB_KIND = "GARMENT_PHOTO_ANALYSIS"
ITEM_ATTRIBUTES_VERSION = "garment-attrs-v1"
TAXONOMY_VERSION = "v1"


# --- uploads ---------------------------------------------------------------


def _require_consent(db: Session, user_id: uuid.UUID) -> None:
    settings_json = db.scalar(select(UserProfile.settings).where(UserProfile.user_id == user_id))
    if (settings_json or {}).get("ai_processing_consent") is not True:
        raise ApiError(
            403,
            "consent_required",
            "Photos are analysed by OpenAI. Set settings.ai_processing_consent = true "
            "on your profile to agree, then upload again.",
        )


def _require_quota(db: Session, user_id: uuid.UUID) -> None:
    since = datetime.now(UTC) - timedelta(days=1)
    count = db.scalar(
        select(func.count())
        .select_from(MediaUpload)
        .where(MediaUpload.user_id == user_id, MediaUpload.created_at >= since)
    )
    if count >= get_settings().uploads_per_user_per_day:
        raise ApiError(429, "upload_quota_reached", "Daily photo limit reached. Try tomorrow.")


def create_upload(
    db: Session, storage: Storage, user_id: uuid.UUID, raw: bytes
) -> tuple[MediaUpload, ProcessingJob, bool]:
    """Returns (upload, job, created). Re-uploading the same photo returns the
    existing upload and its job instead of paying for a second analysis."""
    _require_consent(db, user_id)
    settings = get_settings()
    try:
        image = images.normalise_upload(
            raw, max_bytes=settings.upload_max_bytes, max_pixels=settings.upload_max_pixels
        )
    except images.InvalidImage as exc:
        raise ApiError(422, "invalid_image", str(exc)) from exc

    existing = db.scalar(
        select(MediaUpload).where(
            MediaUpload.user_id == user_id, MediaUpload.checksum == image.checksum
        )
    )
    if existing is not None:
        job = db.scalar(
            select(ProcessingJob)
            .where(ProcessingJob.upload_id == existing.id, ProcessingJob.user_id == user_id)
            .order_by(ProcessingJob.created_at.desc())
        )
        if job is not None:
            return existing, job, False

    _require_quota(db, user_id)
    upload_id = uuid.uuid4()
    key = upload_key(user_id, upload_id)
    storage.put(key, image.data)
    try:
        upload = MediaUpload(
            id=upload_id,
            user_id=user_id,
            object_key=key,
            mime_type=image.mime_type,
            file_size_bytes=len(image.data),
            checksum=image.checksum,
            width=image.width,
            height=image.height,
        )
        db.add(upload)
        db.flush()
        job = queue.enqueue(db, user_id=user_id, upload_id=upload.id, kind=JOB_KIND)
        db.commit()
    except IntegrityError as exc:  # concurrent duplicate upload
        db.rollback()
        storage.delete(key)
        raise ApiError(409, "duplicate_upload", "This photo is already being processed.") from exc
    except Exception:
        db.rollback()
        storage.delete(key)
        raise
    return upload, job, True


def get_upload(db: Session, user_id: uuid.UUID, upload_id: uuid.UUID) -> MediaUpload:
    upload = db.scalar(
        select(MediaUpload).where(MediaUpload.id == upload_id, MediaUpload.user_id == user_id)
    )
    if upload is None:
        raise not_found("Upload")
    return upload


def get_job(db: Session, user_id: uuid.UUID, job_id: uuid.UUID) -> ProcessingJob:
    job = db.scalar(
        select(ProcessingJob).where(ProcessingJob.id == job_id, ProcessingJob.user_id == user_id)
    )
    if job is None:
        raise not_found("Job")
    return job


# --- captures --------------------------------------------------------------


def _captures_query(user_id: uuid.UUID):
    return select(CaptureRecord).where(
        CaptureRecord.user_id == user_id, CaptureRecord.source_type == SOURCE_TYPE
    )


def list_captures(
    db: Session, user_id: uuid.UUID, review_status: str | None, upload_id: uuid.UUID | None
) -> list[CaptureRecord]:
    query = _captures_query(user_id)
    if review_status:
        query = query.where(CaptureRecord.review_status == review_status)
    if upload_id:
        query = query.where(CaptureRecord.source_reference == str(upload_id))
    return list(db.scalars(query.order_by(CaptureRecord.created_at.desc()).limit(200)))


def get_capture(db: Session, user_id: uuid.UUID, capture_id: uuid.UUID) -> CaptureRecord:
    record = db.scalar(_captures_query(user_id).where(CaptureRecord.id == capture_id))
    if record is None:
        raise not_found("Capture")
    return record


def _require_pending(record: CaptureRecord) -> None:
    if record.review_status != "PENDING":
        raise ApiError(409, "already_reviewed", f"This capture is already {record.review_status}.")


def _default_category_id(db: Session, category_name: str) -> uuid.UUID:
    category_id = db.scalar(
        select(Category.id).where(
            Category.name == category_name,
            Category.taxonomy_version == TAXONOMY_VERSION,
            Category.parent_id.is_not(None),
        )
    )
    if category_id is None:
        raise ApiError(422, "unknown_category", "Choose a category for this garment.")
    return category_id


def confirm_capture(
    db: Session,
    storage: Storage,
    user_id: uuid.UUID,
    capture_id: uuid.UUID,
    *,
    category_id: uuid.UUID | None,
    title: str | None,
    corrections: dict[str, Any],
) -> WardrobeItem:
    record = get_capture(db, user_id, capture_id)
    _require_pending(record)
    fields = record.extracted_fields
    garment = fields["garment"]

    if category_id is None:
        category_id = _default_category_id(db, garment["category"])
    else:
        require_leaf_category(db, category_id)

    item = WardrobeItem(
        user_id=user_id,
        category_id=category_id,
        title=(title or garment["name"]).strip()[:255],
        # AI output and user corrections are kept apart; corrections win when read.
        attributes={
            "schema_version": ITEM_ATTRIBUTES_VERSION,
            "ai": garment,
            "user": corrections,
            "needs_better_photo": fields.get("needs_better_photo", False),
            "provenance": {**fields["provenance"], "capture_record_id": str(record.id)},
        },
        availability_status="AVAILABLE",
        source="PHOTO_CAPTURE",
    )
    db.add(item)
    db.flush()

    crop = fields["crop"]
    crop_bytes = storage.get(crop["object_key"])
    db.add(
        GarmentAsset(
            wardrobe_item_id=item.id,
            object_key=crop["object_key"],
            # ORIGINAL = real pixels cropped from the user's own photo (not AI-generated).
            asset_type="ORIGINAL",
            dimensions={"width": crop["width"], "height": crop["height"]},
            checksum=hashlib.sha256(crop_bytes).hexdigest(),
            processing_status="COMPLETED",
            model_version=None,
            mime_type=crop["mime_type"],
            file_size_bytes=len(crop_bytes),
        )
    )
    record.review_status = "CONFIRMED"
    record.extracted_fields = {**fields, "wardrobe_item_id": str(item.id)}
    db.commit()
    db.refresh(item)
    return item


def reject_capture(db: Session, user_id: uuid.UUID, capture_id: uuid.UUID) -> CaptureRecord:
    record = get_capture(db, user_id, capture_id)
    _require_pending(record)
    record.review_status = "REJECTED"
    db.commit()
    return record
