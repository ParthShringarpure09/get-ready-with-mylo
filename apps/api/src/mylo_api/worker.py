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
    handler = HANDLERS.get(job.kind)
    if handler is None:
        queue.mark_failed(db, job, f"No handler for job kind {job.kind!r}.")
        return True
    handler(db, job, providers, storage)
    return True


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    settings = get_settings()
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
        with SessionLocal() as db:
            busy = run_once(db, providers, storage, worker_id)
        if not busy:
            time.sleep(settings.worker_poll_seconds)


if __name__ == "__main__":
    main()
