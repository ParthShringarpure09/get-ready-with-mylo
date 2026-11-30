"""/uploads, /jobs and /captures routes. All require a signed-in user."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, File, Response, UploadFile, status
from pydantic import BaseModel, ConfigDict, Field

from mylo_api.auth.deps import Auth, DbSession
from mylo_api.captures import service
from mylo_api.config import get_settings
from mylo_api.core.errors import ApiError, not_found
from mylo_api.media.storage import Storage, StorageDep
from mylo_api.wardrobe.schemas import ItemOut

router = APIRouter(tags=["capture"])


def _image_response(storage: Storage, key: str) -> Response:
    try:
        data = storage.get(key)
    except (FileNotFoundError, ValueError) as exc:
        raise not_found("Image") from exc
    return Response(
        content=data,
        media_type="image/jpeg",
        headers={"Cache-Control": "private, max-age=300", "X-Content-Type-Options": "nosniff"},
    )


# --- schemas -------------------------------------------------------------


class UploadOut(BaseModel):
    upload_id: uuid.UUID
    job_id: uuid.UUID
    job_status: str
    duplicate: bool
    width: int
    height: int


class JobOut(BaseModel):
    id: uuid.UUID
    upload_id: uuid.UUID
    status: str
    attempts: int
    max_attempts: int
    last_error: str | None
    capture_record_ids: list[uuid.UUID]
    # Found, but probably not the user's (shown separately on Review).
    incidental_capture_ids: list[uuid.UUID]
    # The model's note about the photo (lighting, why nothing was found).
    notes: str | None
    created_at: datetime
    finished_at: datetime | None


class CaptureOut(BaseModel):
    id: uuid.UUID
    upload_id: uuid.UUID
    review_status: str
    needs_better_photo: bool
    incidental: bool
    garment: dict[str, Any]
    provenance: dict[str, Any]
    wardrobe_item_id: uuid.UUID | None
    # Live from the database: for confirmed captures, whether the garment is
    # still in the wardrobe (False after it was deleted).
    in_wardrobe: bool | None = None
    # For pending captures: an owned garment that looks like the same thing.
    duplicate_of: dict[str, str] | None = None
    # Pending again after being deleted: offered back, not new. `previous` is
    # what the owner had named and filed it as (absent for older deletions).
    previously_removed: bool = False
    previous: dict[str, str] | None = None
    created_at: datetime


class ConfirmIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category_id: uuid.UUID | None = None  # default: the AI's category
    title: str | None = Field(default=None, min_length=1, max_length=255)
    # User corrections, stored separately from the AI output.
    corrections: dict[str, Any] = Field(default_factory=dict)


def _capture_out(record, info: dict | None = None) -> CaptureOut:
    f = record.extracted_fields
    info = info or {}
    return CaptureOut(
        in_wardrobe=info.get("in_wardrobe"),
        duplicate_of=info.get("duplicate_of"),
        previously_removed=info.get("previously_removed", False),
        previous=info.get("previous"),
        id=record.id,
        upload_id=uuid.UUID(record.source_reference),
        review_status=record.review_status,
        needs_better_photo=f.get("needs_better_photo", False),
        incidental=f.get("incidental", False),
        garment=f["garment"],
        provenance=f["provenance"],
        wardrobe_item_id=f.get("wardrobe_item_id"),
        created_at=record.created_at,
    )


# --- routes ----------------------------------------------------------------


@router.post("/uploads", response_model=UploadOut, status_code=status.HTTP_202_ACCEPTED)
async def upload_photo(
    auth: Auth, db: DbSession, file: Annotated[UploadFile, File()], storage: StorageDep
) -> Any:
    limit = get_settings().upload_max_bytes
    raw = await file.read(limit + 1)  # never read more than the limit + 1 byte
    if len(raw) > limit:
        raise ApiError(413, "file_too_large", f"The file is larger than {limit // 2**20} MB.")
    upload, job, created = service.create_upload(db, storage, auth.user.id, raw)
    return UploadOut(
        upload_id=upload.id,
        job_id=job.id,
        job_status=job.status,
        duplicate=not created,
        width=upload.width,
        height=upload.height,
    )


@router.get("/uploads/{upload_id}/image")
def upload_image(upload_id: uuid.UUID, auth: Auth, db: DbSession, storage: StorageDep):
    upload = service.get_upload(db, auth.user.id, upload_id)
    return _image_response(storage, upload.object_key)


@router.get("/jobs/{job_id}", response_model=JobOut)
def get_job(job_id: uuid.UUID, auth: Auth, db: DbSession) -> Any:
    job = service.get_job(db, auth.user.id, job_id)
    return JobOut(
        id=job.id,
        upload_id=job.upload_id,
        status=job.status,
        attempts=job.attempts,
        max_attempts=job.max_attempts,
        last_error=job.last_error,
        capture_record_ids=(job.result or {}).get("capture_record_ids", []),
        incidental_capture_ids=(job.result or {}).get("incidental_capture_ids", []),
        notes=(job.result or {}).get("image_notes"),
        created_at=job.created_at,
        finished_at=job.finished_at,
    )


@router.get("/captures", response_model=list[CaptureOut])
def list_captures(
    auth: Auth,
    db: DbSession,
    review_status: Literal["PENDING", "CONFIRMED", "REJECTED"] | None = None,
    upload_id: uuid.UUID | None = None,
) -> Any:
    records = service.list_captures(db, auth.user.id, review_status, upload_id)
    info = service.annotate(db, auth.user.id, records)
    return [_capture_out(r, info[r.id]) for r in records]


@router.get("/captures/{capture_id}", response_model=CaptureOut)
def get_capture(capture_id: uuid.UUID, auth: Auth, db: DbSession) -> Any:
    record = service.get_capture(db, auth.user.id, capture_id)
    return _capture_out(record, service.annotate(db, auth.user.id, [record])[record.id])


@router.get("/captures/{capture_id}/image")
def capture_image(capture_id: uuid.UUID, auth: Auth, db: DbSession, storage: StorageDep):
    record = service.get_capture(db, auth.user.id, capture_id)
    service.ensure_crop(db, storage, record)  # re-cut if its garment was deleted
    return _image_response(storage, record.extracted_fields["crop"]["object_key"])


@router.post(
    "/captures/{capture_id}/confirm", response_model=ItemOut, status_code=status.HTTP_201_CREATED
)
def confirm_capture(
    capture_id: uuid.UUID, body: ConfirmIn, auth: Auth, db: DbSession, storage: StorageDep
) -> Any:
    return service.confirm_capture(
        db,
        storage,
        auth.user.id,
        capture_id,
        category_id=body.category_id,
        title=body.title,
        corrections=body.corrections,
    )


@router.post("/captures/{capture_id}/reject", response_model=CaptureOut)
def reject_capture(capture_id: uuid.UUID, auth: Auth, db: DbSession) -> Any:
    return _capture_out(service.reject_capture(db, auth.user.id, capture_id))
