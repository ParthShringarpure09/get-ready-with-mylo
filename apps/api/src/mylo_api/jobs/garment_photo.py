"""Handler for GARMENT_PHOTO_ANALYSIS jobs.

photo (original, private) -> downscaled copy -> vision analysis ->
one `capture_records` row per garment (review_status PENDING) + a crop of
each garment from the real photo.

Idempotent: capture rows are written in the same transaction that marks the
job COMPLETED, and crop keys are deterministic per job, so a retry after a
crash overwrites rather than duplicates.
"""

from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from mylo_api.config import get_settings
from mylo_api.intelligence.analyzer import AnalysisError, GarmentAnalyzer
from mylo_api.intelligence.schemas import ANALYSIS_SCHEMA_VERSION
from mylo_api.jobs import queue
from mylo_api.media import images
from mylo_api.media.storage import Storage, crop_key
from mylo_api.models.capture import CaptureRecord
from mylo_api.models.job import ProcessingJob
from mylo_api.models.media import MediaUpload

log = logging.getLogger(__name__)

SOURCE_TYPE = "GARMENT_PHOTO"
# At these levels a full garment record would be largely invented: keep the
# record but flag it so the app asks for a better photo. "partial" was added
# after the first live run (29 Nov 2026), where a mostly hidden waistcoat and
# a jacket inside a garment bag came back as "partial", not "minimal".
# Below this, too much of the garment is invented to make a product image
# automatically (the user can still ask for one). Partly visible or cut-off
# garments still get one: the image model fills in hidden parts, the image is
# always labelled as generated, and the colour check still applies.
LOW_VISIBILITY = {"minimal"}


def run(db: Session, job: ProcessingJob, analyzer: GarmentAnalyzer, storage: Storage) -> None:
    upload = db.get(MediaUpload, job.upload_id)
    if upload is None or upload.user_id != job.user_id:  # also enforced by the composite FK
        queue.mark_failed(db, job, "Upload not found.")
        return

    try:
        original = storage.get(upload.object_key)
        small = images.downscale_jpeg(original, get_settings().analysis_max_side)
        outcome = analyzer.analyse(small)
        problems = outcome.analysis.validate_ranges()
        if problems:
            raise AnalysisError("Invalid analysis: " + "; ".join(problems[:3]))
    except AnalysisError as exc:
        log.warning("garment analysis failed", extra={"job_id": str(job.id), "error": str(exc)})
        queue.mark_failed(db, job, str(exc))
        return
    except Exception as exc:  # noqa: BLE001 - never crash the worker loop
        log.exception("garment analysis crashed", extra={"job_id": str(job.id)})
        queue.mark_failed(db, job, f"Processing error: {type(exc).__name__}")
        return

    provenance = {
        "job_id": str(job.id),
        "upload_id": str(upload.id),
        "model": outcome.model,
        "prompt_version": outcome.prompt_version,
        "schema_version": ANALYSIS_SCHEMA_VERSION,
    }
    try:
        capture_ids, incidental_ids = _write_captures(
            db, job, upload, original, outcome, provenance, storage
        )
    except Exception as exc:  # noqa: BLE001
        db.rollback()  # nothing from this attempt is kept
        log.exception("saving captures failed", extra={"job_id": str(job.id)})
        queue.mark_failed(db, job, f"Saving results failed: {type(exc).__name__}")
        return

    queue.mark_completed(
        db,
        job,
        {
            **provenance,
            "capture_record_ids": capture_ids,
            # Items the model thought were not the user's (e.g. worn at the edge
            # of the frame). Kept as captures, flagged, so a wrong call can be
            # undone on the Review page instead of the garment being lost.
            "incidental_capture_ids": incidental_ids,
            "garment_count": len(capture_ids),
            "usage": outcome.usage,
            "image_notes": outcome.analysis.image_notes,
        },
    )
    db.commit()


def _write_captures(
    db, job, upload, original, outcome, provenance, storage
) -> tuple[list[str], list[str]]:
    capture_ids, incidental_ids = [], []
    for index, garment in enumerate(outcome.analysis.garments):
        b = garment.bbox
        crop, cw, ch = images.crop_normalised(original, b.x, b.y, b.w, b.h)
        key = crop_key(job.user_id, job.id, index)
        storage.put(key, crop)
        needs_better_photo = garment.visibility in LOW_VISIBILITY
        record = CaptureRecord(
            user_id=job.user_id,
            source_type=SOURCE_TYPE,
            source_reference=str(upload.id),
            extracted_fields={
                "garment": garment.model_dump(),
                "index": index,
                "needs_better_photo": needs_better_photo,
                "incidental": not garment.is_main_subject,
                "crop": {"object_key": key, "width": cw, "height": ch, "mime_type": "image/jpeg"},
                "provenance": provenance,
            },
            confidence=None,  # deliberately unset: model confidence is not calibrated
            review_status="PENDING",
        )
        db.add(record)
        db.flush()
        (capture_ids if garment.is_main_subject else incidental_ids).append(str(record.id))

    return capture_ids, incidental_ids
