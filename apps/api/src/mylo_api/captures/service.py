"""Uploads, jobs and capture review. Every function is scoped to an owner id.

Flow: upload photo -> job analyses it -> one capture record per garment
(PENDING) -> the user confirms (creates a wardrobe item, source PHOTO_CAPTURE,
with the garment's crop as its ORIGINAL asset) or rejects it.
"""

from __future__ import annotations

import hashlib
import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from mylo_api.config import get_settings
from mylo_api.core import ai_budget
from mylo_api.core.errors import ApiError, not_found
from mylo_api.jobs import queue
from mylo_api.jobs.garment_embedding import request_embedding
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
RECONSTRUCTION_KIND = "GARMENT_RECONSTRUCTION"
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
    # Counts analyses, not uploads, so re-analysing a photo uses the allowance too.
    count = db.scalar(
        select(func.count())
        .select_from(ProcessingJob)
        .where(
            ProcessingJob.user_id == user_id,
            ProcessingJob.kind == JOB_KIND,
            ProcessingJob.created_at >= since,
        )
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
            .where(
                ProcessingJob.upload_id == existing.id,
                ProcessingJob.user_id == user_id,
                ProcessingJob.kind == JOB_KIND,
            )
            .order_by(ProcessingJob.created_at.desc())
        )
        # Reuse a running analysis, or one that found garments. A photo whose
        # last analysis failed or found nothing is analysed again: the prompt
        # may have improved, and the user is clearly asking for another try.
        if job is not None and (
            job.status in ("PENDING", "QUEUED", "PROCESSING")
            or (job.status == "COMPLETED" and (job.result or {}).get("capture_record_ids"))
        ):
            if job.status == "COMPLETED":
                # Sending the photo again is a request to add from it again:
                # garments deleted since are offered back (active ones aren't).
                reopen_removed(db, storage, user_id, existing.id)
                db.commit()
            return existing, job, False
        _require_quota(db, user_id)
        ai_budget.require_available(db)
        job = queue.enqueue(db, user_id=user_id, upload_id=existing.id, kind=JOB_KIND)
        db.commit()
        return existing, job, False

    _require_quota(db, user_id)
    ai_budget.require_available(db)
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
    # Added back after being deleted: as the owner left it, unless they now
    # choose otherwise.
    before = fields.get("removed_item") or {}
    title = title or before.get("title")
    corrections = corrections or before.get("user") or {}
    if category_id is None and before.get("category_id"):
        candidate = uuid.UUID(before["category_id"])
        if db.scalar(
            select(Category.id).where(Category.id == candidate, Category.parent_id.is_not(None))
        ):
            category_id = candidate

    if category_id is None:
        category_id = _default_category_id(db, garment["category"])
    else:
        require_leaf_category(db, category_id)

    item = WardrobeItem(
        user_id=user_id,
        category_id=category_id,
        title=(title or garment.get("short_name") or garment["name"]).strip()[:255],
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
    crop_bytes = ensure_crop(db, storage, record)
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
    kept = {k: v for k, v in fields.items() if k != "removed_item"}
    if before:
        kept["restored"] = {
            "at": datetime.now(UTC).isoformat(),
            "previous_item_id": before.get("item_id"),
        }
    record.extracted_fields = {**kept, "wardrobe_item_id": str(item.id)}
    db.flush()

    # Clean product image, generated in the background. Not for garments the
    # analysis flagged as mostly hidden: that image would be largely invented.
    if get_settings().reconstruction_enabled:
        if fields.get("needs_better_photo"):
            _set_reconstruction(item, {"status": "NOT_QUEUED", "reason": "needs_better_photo"})
        elif _reconstructions_today(db, user_id) >= get_settings().reconstructions_per_user_per_day:
            _set_reconstruction(item, {"status": "NOT_QUEUED", "reason": "daily_limit"})
        elif ai_budget.is_exhausted(db):
            _set_reconstruction(item, {"status": "NOT_QUEUED", "reason": "ai_paused"})
        else:
            _enqueue_reconstruction(db, user_id, item)
    request_embedding(db, user_id=user_id, item_id=item.id, upload_id=upload_id_of(item))
    db.commit()
    db.refresh(item)
    return item


# --- reconstruction ----------------------------------------------------------


def upload_id_of(item: WardrobeItem) -> uuid.UUID | None:
    raw = ((item.attributes or {}).get("provenance") or {}).get("upload_id")
    return uuid.UUID(raw) if raw else None


def _set_reconstruction(item: WardrobeItem, value: dict[str, Any]) -> None:
    item.attributes = {**(item.attributes or {}), "reconstruction": value}


def _reconstructions_today(db: Session, user_id: uuid.UUID) -> int:
    since = datetime.now(UTC) - timedelta(days=1)
    return db.scalar(
        select(func.count())
        .select_from(ProcessingJob)
        .where(
            ProcessingJob.user_id == user_id,
            ProcessingJob.kind == RECONSTRUCTION_KIND,
            ProcessingJob.created_at >= since,
        )
    )


def _enqueue_reconstruction(db: Session, user_id: uuid.UUID, item: WardrobeItem) -> ProcessingJob:
    upload_id = uuid.UUID((item.attributes or {})["provenance"]["upload_id"])
    job = queue.enqueue(
        db,
        user_id=user_id,
        upload_id=upload_id,
        kind=RECONSTRUCTION_KIND,
        payload={"wardrobe_item_id": str(item.id)},
    )
    db.flush()
    _set_reconstruction(item, {"status": "QUEUED", "job_id": str(job.id)})
    return job


def request_reconstruction(db: Session, user_id: uuid.UUID, item_id: uuid.UUID) -> ProcessingJob:
    """User-triggered (re)generation of a garment's product image."""
    from mylo_api.wardrobe.service import get_item

    item = get_item(db, user_id, item_id)
    if "upload_id" not in ((item.attributes or {}).get("provenance") or {}):
        raise ApiError(422, "no_source_photo", "Only garments added from a photo can be rendered.")
    status_ = ((item.attributes or {}).get("reconstruction") or {}).get("status")
    if status_ in ("QUEUED", "PROCESSING"):
        raise ApiError(409, "already_queued", "An image is already being generated.")
    if _reconstructions_today(db, user_id) >= get_settings().reconstructions_per_user_per_day:
        raise ApiError(429, "reconstruction_quota_reached", "Daily image limit reached.")
    ai_budget.require_available(db)
    job = _enqueue_reconstruction(db, user_id, item)
    db.commit()
    return job


def ensure_crop(db: Session, storage: Storage, record: CaptureRecord) -> bytes:
    """The capture's crop. Deleting its garment deletes that file; it is cut
    again from the original photo (which is kept) when needed."""
    crop = record.extracted_fields["crop"]
    try:
        return storage.get(crop["object_key"])
    except FileNotFoundError:  # both storage backends raise this for a missing key
        pass
    upload = db.scalar(
        select(MediaUpload).where(
            MediaUpload.user_id == record.user_id,
            MediaUpload.id == uuid.UUID(record.source_reference),
        )
    )
    if upload is None:
        raise not_found("Photo")
    b = record.extracted_fields["garment"]["bbox"]
    data, _, _ = images.crop_normalised(
        storage.get(upload.object_key), b["x"], b["y"], b["w"], b["h"]
    )
    storage.put(crop["object_key"], data)
    return data


def reopen_removed(
    db: Session, storage: Storage, user_id: uuid.UUID, upload_id: uuid.UUID
) -> list[uuid.UUID]:
    """Garments from this photo that were added and later deleted go back to
    PENDING, so they can be added again. Garments still in the wardrobe stay
    as they are (no duplicates); ones the owner said weren't theirs stay so."""
    records = list(
        db.scalars(
            _captures_query(user_id).where(
                CaptureRecord.source_reference == str(upload_id),
                CaptureRecord.review_status == "CONFIRMED",
            )
        )
    )
    ids = [r.extracted_fields.get("wardrobe_item_id") for r in records]
    alive = {
        str(i)
        for i in db.scalars(
            select(WardrobeItem.id).where(
                WardrobeItem.user_id == user_id,
                WardrobeItem.id.in_([uuid.UUID(x) for x in ids if x]),
            )
        )
    }
    reopened = []
    for record in records:
        fields = record.extracted_fields or {}
        if str(fields.get("wardrobe_item_id")) in alive:
            continue
        ensure_crop(db, storage, record)
        kept = {k: v for k, v in fields.items() if k not in ("wardrobe_item_id", "restored")}
        # Deleted before this note existed: remember at least which garment it was.
        kept.setdefault("removed_item", {"item_id": fields.get("wardrobe_item_id")})
        record.extracted_fields = kept
        record.review_status = "PENDING"
        reopened.append(record.id)
    db.flush()
    return reopened


def reject_capture(db: Session, user_id: uuid.UUID, capture_id: uuid.UUID) -> CaptureRecord:
    record = get_capture(db, user_id, capture_id)
    _require_pending(record)
    record.review_status = "REJECTED"
    db.commit()
    return record


# --- live status for review screens and Mylo -----------------------------

_STOP = {"a", "and", "the", "with", "of", "in", "on"}


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]+", text.lower()) if w not in _STOP and len(w) > 1}


def annotate(
    db: Session, user_id: uuid.UUID, records: list[CaptureRecord]
) -> dict[uuid.UUID, dict]:
    """What the database says about each capture *now*:

    - `in_wardrobe`: for confirmed captures, whether the garment it became
      still exists (False once the owner deleted it); None otherwise.
    - `duplicate_of`: for pending captures, an owned garment that looks like
      the same thing (same category and colour family, similar name), so
      Mylo can ask "you may already have this".
    - `previously_removed`: a pending capture whose garment was added, then
      deleted, and is now offered back (the photo was sent again).
    """
    from mylo_api.assistant.colours import garment_colour
    from mylo_api.intelligence.fidelity import delta_e_2000, hex_to_lab

    items = list(db.scalars(select(WardrobeItem).where(WardrobeItem.user_id == user_id)))
    by_id = {str(i.id): i for i in items}
    leaf = {
        name: cid
        for name, cid in db.execute(
            select(Category.name, Category.id).where(
                Category.taxonomy_version == TAXONOMY_VERSION, Category.parent_id.is_not(None)
            )
        )
    }
    out: dict[uuid.UUID, dict] = {}
    for r in records:
        f = r.extracted_fields or {}
        info: dict = {
            "in_wardrobe": None,
            "duplicate_of": None,
            "previously_removed": r.review_status == "PENDING" and bool(f.get("removed_item")),
            "previous": None,
        }
        before = f.get("removed_item") or {}
        if info["previously_removed"] and before.get("title"):
            info["previous"] = {"title": before["title"], "category_id": before.get("category_id")}
        if r.review_status == "CONFIRMED":
            info["in_wardrobe"] = str(f.get("wardrobe_item_id")) in by_id
        elif r.review_status == "PENDING":
            g = f.get("garment") or {}
            cid = leaf.get(g.get("category"))
            mine = garment_colour({"ai": g})
            words = _words(g.get("short_name") or g.get("name") or "")
            for item in items:
                if item.category_id != cid:
                    continue
                theirs = garment_colour(item.attributes or {})
                if not set(mine["families"]) & set(theirs["families"]):
                    continue
                overlap = words & _words(item.title)
                close = len(overlap) / max(1, len(words | _words(item.title))) >= 0.34
                if not close and mine["hex"] and theirs["hex"]:
                    try:
                        close = delta_e_2000(hex_to_lab(mine["hex"]), hex_to_lab(theirs["hex"])) < 8
                    except ValueError:
                        close = False
                if close:
                    info["duplicate_of"] = {"id": str(item.id), "title": item.title}
                    break
        out[r.id] = info
    return out
