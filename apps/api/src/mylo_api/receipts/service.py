"""Add garments from a receipt: read it (one paid call), then add the lines
the owner ticks. The receipt image is never stored."""

from __future__ import annotations

import logging
import re
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from mylo_api.config import get_settings
from mylo_api.core import ai_budget
from mylo_api.core.errors import ApiError
from mylo_api.core.rate_limit import SlidingWindowLimiter
from mylo_api.jobs.garment_embedding import request_embedding
from mylo_api.media import images
from mylo_api.models.profile import UserProfile
from mylo_api.models.wardrobe import WardrobeItem
from mylo_api.receipts.model import RECEIPT_SCHEMA_VERSION, ReceiptError, ReceiptReader
from mylo_api.wardrobe.basics import ATTRS_VERSION, KIND_BY_CATEGORY, leaf_ids

log = logging.getLogger(__name__)
OPERATION = "RECEIPT_READING"
DAY = 24 * 3600
MAX_SIDE = 2048  # receipts are text: keep enough pixels to read small print
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")

receipt_limiter = SlidingWindowLimiter()


def _require_consent(db: Session, user_id: uuid.UUID) -> None:
    settings_json = db.scalar(select(UserProfile.settings).where(UserProfile.user_id == user_id))
    if (settings_json or {}).get("ai_processing_consent") is not True:
        raise ApiError(
            403,
            "consent_required",
            "Receipts are read by OpenAI. Agree to AI processing first, then try again.",
        )


def read(db: Session, user_id: uuid.UUID, raw: bytes, reader: ReceiptReader) -> dict[str, Any]:
    s = get_settings()
    _require_consent(db, user_id)
    try:
        image = images.normalise_upload(
            raw, max_bytes=s.upload_max_bytes, max_pixels=s.upload_max_pixels
        )
    except images.InvalidImage as exc:
        raise ApiError(422, "invalid_image", str(exc)) from exc
    if not receipt_limiter.hit(str(user_id), s.receipts_per_user_per_day, DAY):
        raise ApiError(429, "receipt_limit", "You've read today's receipts. Try again tomorrow.")
    if not ai_budget.reserve(db, operation=OPERATION, user_id=user_id, job_id=None):
        db.rollback()
        raise ApiError(503, "ai_paused", "Receipt reading is paused for now. Try again later.")
    db.commit()

    try:
        outcome = reader.read(images.downscale_jpeg(image.data, MAX_SIDE))
    except ReceiptError as exc:
        log.warning("receipt reading failed: %s", exc)
        raise ApiError(
            502, "receipt_failed", "Mylo couldn't read that receipt. Try again."
        ) from exc
    log.info("receipt read: %d lines, usage=%s", len(outcome.reading.lines), outcome.usage)

    reading = outcome.reading
    if not reading.is_receipt:
        raise ApiError(
            422, "not_a_receipt", "That doesn't look like a receipt or order confirmation."
        )
    leaf = leaf_ids(db)
    lines = []
    for line in reading.lines[:50]:
        if line.category not in leaf:
            continue
        hex_ = line.colour_hex if line.colour_hex and _HEX.match(line.colour_hex) else None
        lines.append({
            "name": line.name.strip()[:120] or "Garment",
            "category": line.category,
            "category_id": leaf[line.category][0],
            "colour_name": (line.colour_name or "").strip()[:40] or None,
            "colour_hex": hex_.lower() if hex_ else None,
            "size": (line.size or "").strip()[:20] or None,
            "quantity": max(1, min(line.quantity, 20)),
            "price": line.price if line.price is not None and line.price >= 0 else None,
            "currency": (line.currency or "").strip().upper()[:3] or None,
        })  # fmt: skip
    return {
        "store": (reading.store or "").strip()[:80] or None,
        "purchase_date": (reading.purchase_date or "").strip()[:10] or None,
        "lines": lines,
        "model": outcome.model,
    }


def add(
    db: Session,
    user_id: uuid.UUID,
    lines: list[Any],
    store: str | None,
    purchase_date: str | None,
) -> list[WardrobeItem]:
    """Create one wardrobe item per ticked line. Entered as the owner's data."""
    by_id = {cid: name for name, (cid, _group) in leaf_ids(db).items()}
    created = []
    for line in lines:
        category = by_id.get(line.category_id)
        if category is None:
            raise ApiError(422, "validation_error", "Choose a garment category for each item.")
        user: dict[str, Any] = {}
        if line.colour_name or line.colour_hex:
            user["primary_colour"] = {"name": line.colour_name, "hex": line.colour_hex}
        purchase = {
            "store": store, "date": purchase_date, "size": line.size,
            "price": line.price, "currency": line.currency,
        }  # fmt: skip
        attrs: dict[str, Any] = {
            "schema_version": ATTRS_VERSION,
            "user": user,
            "purchase": {k: v for k, v in purchase.items() if v is not None},
            "provenance": {"source": "receipt", "schema": RECEIPT_SCHEMA_VERSION},
        }
        if kind := KIND_BY_CATEGORY.get(category):
            attrs["art_kind"] = kind
        name = line.name.strip()
        item = WardrobeItem(
            user_id=user_id,
            category_id=line.category_id,
            title=name[0].upper() + name[1:],
            attributes=attrs,
            availability_status="AVAILABLE",
            source="MANUAL",
        )
        db.add(item)
        created.append(item)
    db.flush()
    for item in created:
        request_embedding(db, user_id=user_id, item_id=item.id)
    db.commit()
    for item in created:
        db.refresh(item)
    return created
