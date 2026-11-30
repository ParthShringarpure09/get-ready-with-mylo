"""Postgres-backed job queue.

- enqueue: insert a QUEUED row in the caller's transaction (so a job exists
  if and only if the upload committed).
- claim: `FOR UPDATE SKIP LOCKED` lets several workers run safely; each job
  is claimed by exactly one. A PROCESSING job whose lock is older than
  `job_stale_after_seconds` (worker crashed) is reclaimed.
- Delivery is at-least-once: handlers must be idempotent.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import and_, or_, select, true
from sqlalchemy.orm import Session

from mylo_api.config import get_settings
from mylo_api.models.job import ProcessingJob


def _now() -> datetime:
    return datetime.now(UTC)


def enqueue(
    db: Session,
    *,
    user_id: uuid.UUID,
    upload_id: uuid.UUID,
    kind: str,
    payload: dict[str, Any] | None = None,
) -> ProcessingJob:
    job = ProcessingJob(
        user_id=user_id,
        upload_id=upload_id,
        kind=kind,
        payload=payload,
        status="QUEUED",
        attempts=0,
        max_attempts=get_settings().job_max_attempts,
        run_after=_now(),
    )
    db.add(job)
    return job


def claim_next(
    db: Session, worker_id: str, kinds: tuple[str, ...] | None = None
) -> ProcessingJob | None:
    """Claim one runnable job (of `kinds`, if given) and commit the claim.
    Returns None if idle."""
    now = _now()
    stale_before = now - timedelta(seconds=get_settings().job_stale_after_seconds)
    job = db.scalar(
        select(ProcessingJob)
        .where(
            or_(
                and_(ProcessingJob.status == "QUEUED", ProcessingJob.run_after <= now),
                and_(ProcessingJob.status == "PROCESSING", ProcessingJob.locked_at < stale_before),
            )
        )
        .where(ProcessingJob.kind.in_(kinds) if kinds else true())
        .order_by(ProcessingJob.run_after)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if job is None:
        db.rollback()
        return None
    job.status = "PROCESSING"
    job.attempts += 1
    job.locked_at = now
    job.locked_by = worker_id
    job.started_at = job.started_at or now
    db.commit()
    return job


def mark_completed(db: Session, job: ProcessingJob, result: dict[str, Any]) -> None:
    """Caller commits, so the job's results and its completion land together."""
    job.status = "COMPLETED"
    job.result = result
    job.last_error = None
    job.locked_at = None
    job.locked_by = None
    job.finished_at = _now()


def mark_failed(db: Session, job: ProcessingJob, error: str) -> None:
    """Retry with exponential backoff, or give up after max_attempts."""
    settings = get_settings()
    job.last_error = error[:500]
    job.locked_at = None
    job.locked_by = None
    if job.attempts >= job.max_attempts:
        job.status = "FAILED"
        job.finished_at = _now()
    else:
        delay = settings.job_retry_base_seconds * (2 ** (job.attempts - 1))
        job.status = "QUEUED"
        job.run_after = _now() + timedelta(seconds=delay)
    db.commit()


def defer(db: Session, job: ProcessingJob, *, seconds: int, reason: str) -> None:
    """Put a claimed job back without spending an attempt (e.g. the AI
    budget is used up). It runs again after `seconds`."""
    job.status = "QUEUED"
    job.attempts = max(job.attempts - 1, 0)
    job.locked_at = None
    job.locked_by = None
    job.last_error = reason[:500]
    job.run_after = _now() + timedelta(seconds=seconds)
    db.commit()
