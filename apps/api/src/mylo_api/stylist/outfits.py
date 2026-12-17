"""Outfits: created by the stylist, saved, renamed, worn again, deleted.

An outfit keeps a snapshot of its slots in `details`, so a garment deleted
later is reported as missing (its `outfit_items` row cascades away) instead
of the outfit quietly changing. Every interaction is a feedback event.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from mylo_api.core.errors import not_found
from mylo_api.models.feedback import FeedbackEvent
from mylo_api.models.outfit import Outfit, OutfitItem
from mylo_api.models.wardrobe import WardrobeItem
from mylo_api.stylist.garments import Garment

ORDER = {"outer": 0, "top": 1, "one_piece": 2, "bottom": 3, "shoes": 4, "bag": 5, "accessory": 6}


def create(
    db: Session,
    user_id: uuid.UUID,
    picks: list[tuple[str, Garment]],
    details: dict[str, Any],
    context_id: uuid.UUID | None = None,
) -> Outfit:
    """A GENERATED outfit from validated picks (the caller validated them)."""
    picks = sorted(picks, key=lambda p: ORDER.get(p[0], 9))
    outfit = Outfit(
        user_id=user_id,
        context_id=context_id,
        status="GENERATED",
        explanation=details.get("explanation"),
        details={
            **details,
            "slots": [
                {"slot": slot, "item_id": str(g.id), "title": g.title, "category": g.category}
                for slot, g in picks
            ],
        },
    )
    db.add(outfit)
    db.flush()
    for i, (slot, g) in enumerate(picks):
        db.add(OutfitItem(outfit_id=outfit.id, wardrobe_item_id=g.id, role=slot, display_order=i))
    db.flush()
    return outfit


def record(
    db: Session, user_id: uuid.UUID, outfit_id: uuid.UUID, event: str, reason: str | None = None
) -> None:
    db.add(
        FeedbackEvent(
            user_id=user_id,
            outfit_id=outfit_id,
            event_type=event,
            reason=reason,
            timestamp=datetime.now(UTC),
        )
    )


def get(db: Session, user_id: uuid.UUID, outfit_id: uuid.UUID) -> Outfit:
    outfit = db.scalar(select(Outfit).where(Outfit.id == outfit_id, Outfit.user_id == user_id))
    if outfit is None:
        raise not_found("Outfit")
    return outfit


def saved(db: Session, user_id: uuid.UUID) -> list[Outfit]:
    return list(
        db.scalars(
            select(Outfit)
            .where(Outfit.user_id == user_id, Outfit.status == "SAVED")
            .order_by(Outfit.saved_at.desc())
        )
    )


def default_name(outfit: Outfit) -> str:
    d = outfit.details or {}
    occasion = d.get("look_name") or d.get("occasion") or "My look"
    return occasion[:1].upper() + occasion[1:80]


def save(db: Session, user_id: uuid.UUID, outfit_id: uuid.UUID, name: str | None) -> Outfit:
    outfit = get(db, user_id, outfit_id)
    if outfit.status != "SAVED":
        outfit.status = "SAVED"
        outfit.saved_at = datetime.now(UTC)
        record(db, user_id, outfit.id, "SAVED")
    outfit.name = (name or outfit.name or default_name(outfit)).strip()[:80]
    db.flush()
    return outfit


def rename(db: Session, user_id: uuid.UUID, outfit_id: uuid.UUID, name: str) -> Outfit:
    outfit = get(db, user_id, outfit_id)
    outfit.name = name.strip()[:80]
    db.flush()
    return outfit


def unsave(db: Session, user_id: uuid.UUID, outfit_id: uuid.UUID) -> None:
    """Removed from Saved outfits. The record stays (ARCHIVED) so the chat
    that produced it still shows it and the learning signal is kept."""
    outfit = get(db, user_id, outfit_id)
    if outfit.status == "SAVED":
        outfit.status = "ARCHIVED"
        record(db, user_id, outfit.id, "UNSAVED")
    db.flush()


def delete_outfit(db: Session, user_id: uuid.UUID, outfit_id: uuid.UUID) -> None:
    outfit = get(db, user_id, outfit_id)
    db.execute(delete(Outfit).where(Outfit.id == outfit.id))
    db.flush()


def worn(db: Session, user_id: uuid.UUID, outfit_id: uuid.UUID) -> Outfit:
    outfit = get(db, user_id, outfit_id)
    outfit.last_worn_at = datetime.now(UTC)
    record(db, user_id, outfit.id, "WORN")
    db.flush()
    return outfit


def view(db: Session, outfit: Outfit) -> dict[str, Any]:
    """The outfit as the app shows it, checked against the wardrobe now:
    a garment deleted since is `missing`, never silently dropped."""
    d = outfit.details or {}
    slots = d.get("slots") or []
    ids = [uuid.UUID(s["item_id"]) for s in slots]
    live = {
        str(i.id): i
        for i in db.scalars(
            select(WardrobeItem).where(
                WardrobeItem.user_id == outfit.user_id, WardrobeItem.id.in_(ids)
            )
        )
    }
    shown = []
    for s in slots:
        item = live.get(s["item_id"])
        shown.append(
            {
                **s,
                "title": item.title if item else s.get("title"),
                "missing": item is None,
                "availability": item.availability_status if item else None,
            }
        )
    return {
        "id": str(outfit.id),
        "name": outfit.name,
        "status": outfit.status,
        "created_at": outfit.created_at.isoformat(),
        "saved_at": outfit.saved_at.isoformat() if outfit.saved_at else None,
        "last_worn_at": outfit.last_worn_at.isoformat() if outfit.last_worn_at else None,
        "occasion": d.get("occasion"),
        "look_name": d.get("look_name"),
        "slots": shown,
        "missing": sum(1 for s in shown if s["missing"]),
        "explanation": d.get("explanation"),
        "tips": d.get("tips") or [],
        "gaps": d.get("gaps") or [],
        "notes": d.get("notes") or [],
        "visualisation": d.get("visualisation") or {},
        "brief_id": d.get("brief_id"),
        "session_id": d.get("session_id"),
    }
