"""`processing_jobs` — durable state for background work.

Design doc §10 approved "PostgreSQL is the source of truth for job state"
and left the table design open. Phase 3a uses Postgres itself as the queue
(approved 2026-11-29): workers claim jobs with `FOR UPDATE SKIP LOCKED`.
No Redis or outbox yet; switching to Celery later keeps this table.

Statuses follow design §10: PENDING, QUEUED, PROCESSING, COMPLETED, FAILED.
Delivery is at-least-once, so every job handler must be idempotent.

ON DELETE: `user_id` -> `users.id` CASCADE; `(upload_id, user_id)` ->
`media_uploads (id, user_id)` CASCADE, which also guarantees a job can
only reference its own user's upload. Reconstruction jobs reference the
garment's source photo as their upload, and the wardrobe item in `payload`.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from mylo_api.db.base import Base
from mylo_api.db.mixins import TimestampMixin, UUIDPrimaryKeyMixin

JOB_STATUSES = ("PENDING", "QUEUED", "PROCESSING", "COMPLETED", "FAILED")
JOB_KINDS = (
    "GARMENT_PHOTO_ANALYSIS",
    "GARMENT_RECONSTRUCTION",
    "GARMENT_EMBEDDING",
    "STYLING_TURN",
)


class ProcessingJob(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "processing_jobs"
    __table_args__ = (
        CheckConstraint(f"status IN {JOB_STATUSES}", name="status_valid"),
        CheckConstraint(f"kind IN {JOB_KINDS}", name="kind_valid"),
        CheckConstraint("attempts >= 0 AND max_attempts >= 1", name="attempts_valid"),
        ForeignKeyConstraint(
            ["upload_id", "user_id"],
            ["media_uploads.id", "media_uploads.user_id"],
            name="fk_processing_jobs_upload_owner",
            ondelete="CASCADE",
        ),
        # The queue's hot path: "next runnable job".
        Index("ix_processing_jobs_status_run_after", "status", "run_after"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # NULL for jobs about garments typed in by hand (no source photo).
    upload_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True, index=True)
    kind: Mapped[str] = mapped_column(String(50), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False)
    run_after: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    locked_by: Mapped[str | None] = mapped_column(String(100), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Short, user-safe error summary. Never contains image data or secrets.
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Job-specific input, e.g. {"wardrobe_item_id": ...} for reconstruction.
    payload: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    # Provenance and accounting: model, prompt version, token usage, capture ids.
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
