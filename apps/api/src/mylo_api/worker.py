"""Background worker: `uv run python -m mylo_api.worker`.

Same codebase as the API, different entry point. Run one or more; the
queue's SKIP LOCKED claim keeps them from processing the same job.
"""

from __future__ import annotations

import logging
import os
import signal
import socket
import time

from sqlalchemy.orm import Session

from mylo_api.config import get_settings
from mylo_api.core import ai_budget
from mylo_api.core.logs import configure_logging, request_id_var
from mylo_api.db.session import SessionLocal
from mylo_api.intelligence.analyzer import AnalysisError, get_analyzer
from mylo_api.intelligence.embeddings import EmbeddingError, get_image_embedder, get_text_embedder
from mylo_api.intelligence.providers import Providers
from mylo_api.intelligence.reconstruction import ReconstructionError, get_generator
from mylo_api.jobs import garment_embedding, garment_photo, garment_reconstruction, queue
from mylo_api.media.storage import Storage, get_storage

log = logging.getLogger("mylo_api.worker")
HANDLERS = {
    "GARMENT_PHOTO_ANALYSIS": lambda db, job, p, s: garment_photo.run(db, job, p.analyzer, s),
    "GARMENT_RECONSTRUCTION": lambda db, job, p, s: garment_reconstruction.run(
        db, job, p.generator, s
    ),
    "GARMENT_EMBEDDING": lambda db, job, p, s: garment_embedding.run(
        db, job, p.text_embedder, p.image_embedder, s
    ),
}


def run_once(db: Session, providers: Providers, storage: Storage, worker_id: str) -> bool:
    """Process at most one job. Returns True if a job was processed."""
    job = queue.claim_next(db, worker_id)
    if job is None:
        return False
    token = request_id_var.set(f"job-{job.id}")
    started = time.perf_counter()
    try:
        handler = HANDLERS.get(job.kind)
        if handler is None:
            queue.mark_failed(db, job, f"No handler for job kind {job.kind!r}.")
            return True
        # Reserve the estimated cost before the paid call; if the month's
        # budget is used up, the job waits without spending an attempt.
        if not ai_budget.reserve(db, operation=job.kind, user_id=job.user_id, job_id=job.id):
            db.rollback()
            wait = get_settings().ai_budget_retry_seconds
            log.warning("AI budget reached; %s deferred", job.kind, extra={"kind": job.kind})
            queue.defer(db, job, seconds=wait, reason="Waiting: monthly AI budget reached.")
            return True
        db.commit()
        handler(db, job, providers, storage)
        duration_ms = round((time.perf_counter() - started) * 1000, 1)
        log.info(
            "job %s %s (attempt %s, %sms)",
            job.kind,
            job.status,
            job.attempts,
            duration_ms,
            extra={
                "kind": job.kind,
                "status": job.status,
                "attempt": job.attempts,
                "duration_ms": duration_ms,
            },
        )
        return True
    finally:
        request_id_var.reset(token)


def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level, settings.json_logs)
    try:
        providers = Providers(
            analyzer=get_analyzer(),
            generator=get_generator(),
            text_embedder=get_text_embedder(),
            image_embedder=get_image_embedder(),
        )
    except (AnalysisError, ReconstructionError, EmbeddingError) as exc:
        raise SystemExit(f"Worker not started: {exc} Add it to apps/api/.env.") from None
    storage = get_storage()
    worker_id = f"{socket.gethostname()}:{os.getpid()}"
    stopping = False

    def _stop(*_: object) -> None:
        nonlocal stopping
        stopping = True
        log.info("stopping after the current job")

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)
    log.info(
        "worker %s started (vision=%s, image=%s, text-embed=%s, image-embed=%s)",
        worker_id,
        settings.openai_vision_model,
        settings.openai_image_model,
        providers.text_embedder.info.model_name,
        providers.image_embedder.info.model_name if providers.image_embedder else "off",
    )
    if providers.image_embedder is None:
        log.warning("image embeddings off: install with `uv sync --extra ml`")

    while not stopping:
        try:
            with SessionLocal() as db:
                busy = run_once(db, providers, storage, worker_id)
        except Exception:  # noqa: BLE001 - e.g. the database restarting; keep the worker alive
            log.exception("worker loop error; retrying shortly")
            busy = False
            time.sleep(min(30.0, settings.worker_poll_seconds * 5))
        if not busy:
            time.sleep(settings.worker_poll_seconds)


if __name__ == "__main__":
    main()
