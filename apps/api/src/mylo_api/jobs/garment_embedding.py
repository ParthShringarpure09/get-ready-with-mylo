"""GARMENT_EMBEDDING jobs: keep a garment's TEXT and IMAGE vectors current.

Queued whenever a garment is created or its searchable content changes
(manual create/edit, photo confirmation, new reconstructed image, seed).
Idempotent and cheap to repeat: each vector stores the checksum of what it
was computed from, so unchanged text/images are skipped.
"""

from __future__ import annotations

import hashlib
import logging
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from mylo_api.intelligence.embeddings import (
    EmbeddingError,
    ImageEmbedder,
    TextEmbedder,
    checksum_text,
)
from mylo_api.intelligence.garment_text import build_search_text
from mylo_api.jobs import queue
from mylo_api.media.storage import Storage
from mylo_api.models.asset import GarmentAsset
from mylo_api.models.category import Category
from mylo_api.models.embedding import Embedding
from mylo_api.models.job import ProcessingJob
from mylo_api.models.wardrobe import WardrobeItem

log = logging.getLogger(__name__)
KIND = "GARMENT_EMBEDDING"


def request_embedding(
    db: Session, *, user_id: uuid.UUID, item_id: uuid.UUID, upload_id: uuid.UUID | None = None
) -> ProcessingJob | None:
    """Queue an embedding refresh unless one is already waiting for this item.
    The caller commits."""
    waiting = db.scalar(
        select(ProcessingJob.id).where(
            ProcessingJob.user_id == user_id,
            ProcessingJob.kind == KIND,
            ProcessingJob.status == "QUEUED",
            ProcessingJob.payload["wardrobe_item_id"].astext == str(item_id),
        )
    )
    if waiting is not None:
        return None
    return queue.enqueue(
        db,
        user_id=user_id,
        upload_id=upload_id,
        kind=KIND,
        payload={"wardrobe_item_id": str(item_id)},
    )


def _upsert(
    db: Session, item: WardrobeItem, modality: str, info, vector: list[float], checksum: str
) -> None:
    row = db.scalar(
        select(Embedding).where(
            Embedding.wardrobe_item_id == item.id,
            Embedding.modality == modality,
            Embedding.model_name == info.model_name,
            Embedding.model_version == info.model_version,
        )
    )
    if row is None:
        row = Embedding(
            wardrobe_item_id=item.id,
            modality=modality,
            model_name=info.model_name,
            model_version=info.model_version,
        )
        db.add(row)
    row.embedding = vector
    row.dimensions = len(vector)
    row.source_checksum = checksum


def _current_checksum(db: Session, item_id: uuid.UUID, modality: str, info) -> str | None:
    return db.scalar(
        select(Embedding.source_checksum).where(
            Embedding.wardrobe_item_id == item_id,
            Embedding.modality == modality,
            Embedding.model_name == info.model_name,
            Embedding.model_version == info.model_version,
        )
    )


def _image_for(db: Session, item: WardrobeItem) -> GarmentAsset | None:
    """Prefer the clean reconstruction when its colour check passed; otherwise
    the crop of the real photo."""
    fid = ((item.attributes or {}).get("reconstruction") or {}).get("fidelity") or {}
    types = ["PROCESSED", "ORIGINAL"] if fid.get("status") == "pass" else ["ORIGINAL"]
    for asset_type in types:
        asset = db.scalar(
            select(GarmentAsset)
            .where(GarmentAsset.wardrobe_item_id == item.id, GarmentAsset.asset_type == asset_type)
            .order_by(GarmentAsset.created_at.desc())
            .limit(1)
        )
        if asset is not None:
            return asset
    return None


def run(
    db: Session,
    job: ProcessingJob,
    text_embedder: TextEmbedder,
    image_embedder: ImageEmbedder | None,
    storage: Storage,
) -> None:
    try:
        item_id = uuid.UUID((job.payload or {})["wardrobe_item_id"])
    except (KeyError, ValueError, TypeError):
        queue.mark_failed(db, job, "Job payload has no valid wardrobe_item_id.")
        return
    item = db.scalar(
        select(WardrobeItem).where(WardrobeItem.id == item_id, WardrobeItem.user_id == job.user_id)
    )
    if item is None:
        queue.mark_completed(db, job, {"skipped": "wardrobe item no longer exists"})
        db.commit()
        return

    result: dict[str, Any] = {"wardrobe_item_id": str(item.id)}
    try:
        category = db.scalar(select(Category.name).where(Category.id == item.category_id))
        text = build_search_text(item.title, category, item.attributes or {})
        text_sum = checksum_text(text)
        info = text_embedder.info
        if _current_checksum(db, item.id, "TEXT", info) == text_sum:
            result["text"] = "unchanged"
        else:
            [vector] = text_embedder.embed_texts([text])
            _upsert(db, item, "TEXT", info, vector, text_sum)
            result["text"] = {"model": info.model_name, "dimensions": len(vector)}

        asset = _image_for(db, item)
        if image_embedder is None:
            result["image"] = "skipped: image embedder not installed"
        elif asset is None:
            result["image"] = "skipped: no image"
        else:
            data = storage.get(asset.object_key)
            img_sum = hashlib.sha256(data).hexdigest()
            iinfo = image_embedder.info
            if _current_checksum(db, item.id, "IMAGE", iinfo) == img_sum:
                result["image"] = "unchanged"
            else:
                vector = image_embedder.embed_image(data)
                _upsert(db, item, "IMAGE", iinfo, vector, img_sum)
                result["image"] = {
                    "model": iinfo.model_name,
                    "dimensions": len(vector),
                    "asset_type": asset.asset_type,
                }
        queue.mark_completed(db, job, result)
        db.commit()
    except EmbeddingError as exc:
        db.rollback()
        queue.mark_failed(db, job, str(exc))
    except Exception as exc:  # noqa: BLE001 - never crash the worker loop
        db.rollback()
        log.exception("embedding crashed", extra={"job_id": str(job.id)})
        queue.mark_failed(db, job, f"Embedding error: {type(exc).__name__}")
