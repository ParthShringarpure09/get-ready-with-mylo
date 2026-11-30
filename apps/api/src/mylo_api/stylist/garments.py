"""What the stylist needs to know about a garment, read once from the
database: its slot role, colour family, formality, seasons, sleeves and heel.

User corrections always win over the photo analysis. Facts that aren't known
stay None, so the rest of the stylist can tell "flat" from "not known".
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from mylo_api.assistant.colours import garment_colour
from mylo_api.intelligence.schemas import HEEL_BANDS_CM
from mylo_api.models.category import Category
from mylo_api.models.wardrobe import WardrobeItem

# Slot role for each leaf category.
ROLE_BY_CATEGORY: dict[str, str] = {
    "T-shirts": "top",
    "Shirts": "top",
    "Polo shirts": "top",
    "Tops and blouses": "top",
    "Knitwear": "top",
    "Sweatshirts and hoodies": "top",
    "Waistcoats": "top",
    "Trousers": "bottom",
    "Jeans": "bottom",
    "Shorts": "bottom",
    "Skirts": "bottom",
    "Suit trousers": "bottom",
    "Dresses": "one_piece",
    "Jumpsuits": "one_piece",
    "Coats": "outer",
    "Jackets": "outer",
    "Suit jackets and blazers": "outer",
    "Formal shoes": "shoes",
    "Heels": "shoes",
    "Trainers": "shoes",
    "Boots": "shoes",
    "Sandals": "shoes",
    "Bags": "bag",
    "Ties": "accessory",
    "Belts": "accessory",
    "Hats": "accessory",
    "Scarves": "accessory",
    "Jewellery": "accessory",
    "Watches": "accessory",
    "Sunglasses": "accessory",
}
SLOTS = ("top", "bottom", "one_piece", "outer", "shoes", "bag", "accessory")
# Tops that can go over a dress or jumpsuit (a jumper over a slip dress).
LAYERING_TOPS = {"Knitwear", "Sweatshirts and hoodies", "Waistcoats"}

BARE_ARM_SLEEVES = ("sleeveless", "strapless", "spaghetti", "strappy", "cap", "short", "halter")
COVERED_SLEEVES = ("long", "three-quarter", "3/4", "elbow", "full")


@dataclass
class Garment:
    id: uuid.UUID
    title: str
    category: str
    group: str | None
    role: str | None
    availability: str
    colour_name: str | None
    colour_hex: str | None
    families: list[str]
    formality: int | None
    seasons: set[str]
    sleeves: str | None  # as described, lower case; None if unknown
    heel_max_cm: float | None  # upper bound of the heel height; None if unknown
    heel_exact: bool  # the owner entered the height
    occasions: list[str] = field(default_factory=list)
    summary: str | None = None
    source: str = "MANUAL"

    @property
    def bare_arms(self) -> bool | None:
        """True if the sleeves leave arms bare, False if covered, None if unknown."""
        if self.role not in ("top", "one_piece"):
            return None
        s = self.sleeves
        if not s:
            return None
        if any(w in s for w in COVERED_SLEEVES):
            return False
        if any(w in s for w in BARE_ARM_SLEEVES):
            return True
        return None

    def brief(self) -> dict[str, Any]:
        """Compact description for a model prompt (ids are the only handle)."""
        out: dict[str, Any] = {
            "id": str(self.id),
            "title": self.title,
            "category": self.category,
            "colour": self.colour_name,
            "families": self.families,
        }
        if self.formality is not None:
            out["formality"] = self.formality
        if self.sleeves:
            out["sleeves"] = self.sleeves
        if self.role == "shoes":
            out["heel_max_cm"] = self.heel_max_cm
        if self.summary:
            out["summary"] = self.summary[:160]
        return out


def _facts(item: WardrobeItem) -> tuple[dict[str, Any], dict[str, Any]]:
    a = item.attributes or {}
    return (a.get("ai") or {}), (a.get("user") or {})


def _value(ai: dict[str, Any], user: dict[str, Any], key: str) -> Any:
    for src in (user, ai):
        v = src.get(key)
        if isinstance(v, dict):
            if v.get("basis") == "unknown":
                continue
            v = v.get("value", v.get("name", v.get("level")))
        if v not in (None, "", []):
            return v
    return None


SEASONS = ("spring", "summer", "autumn", "winter")


def _seasons(raw: Any) -> set[str]:
    found: set[str] = set()
    for s in raw if isinstance(raw, list) else []:
        s = str(s).lower()
        if "all" in s or "year" in s:
            return set(SEASONS)
        found |= {x for x in SEASONS if x in s or (x == "autumn" and "fall" in s)}
    return found


def _heel(category: str, ai: dict[str, Any], user: dict[str, Any]) -> tuple[float | None, bool]:
    exact = user.get("heel_height_cm")
    if isinstance(exact, int | float) and 0 <= exact <= 30:
        return float(exact), True
    band = _value(ai, user, "heel_height")
    if isinstance(band, str) and band.lower() in HEEL_BANDS_CM:
        return HEEL_BANDS_CM[band.lower()], False
    if category == "Trainers":
        return HEEL_BANDS_CM["flat"], False
    return None, False


def to_garment(item: WardrobeItem, cats: dict[uuid.UUID, Category]) -> Garment:
    cat = cats.get(item.category_id)
    parent = cats.get(cat.parent_id) if cat and cat.parent_id else None
    ai, user = _facts(item)
    colour = garment_colour(item.attributes or {})
    formality = _value(ai, user, "formality")
    desc = user.get("descriptions") or ai.get("descriptions") or {}
    category = cat.name if cat else "Unknown"
    heel, exact = _heel(category, ai, user)
    sleeves = _value(ai, user, "sleeve_length")
    return Garment(
        id=item.id,
        title=item.title,
        category=category,
        group=parent.name if parent else None,
        role=ROLE_BY_CATEGORY.get(category),
        availability=item.availability_status,
        colour_name=colour["name"],
        colour_hex=colour["hex"],
        families=colour["families"],
        formality=int(formality) if isinstance(formality, int | float) else None,
        seasons=_seasons(user.get("seasons") or ai.get("seasons")),
        sleeves=str(sleeves).lower() if sleeves else None,
        heel_max_cm=heel,
        heel_exact=exact,
        occasions=[str(o) for o in (user.get("occasions") or ai.get("occasions") or [])][:6],
        summary=(desc.get("short") or desc.get("visual")) if isinstance(desc, dict) else None,
        source=item.source,
    )


def categories(db: Session) -> dict[uuid.UUID, Category]:
    return {c.id: c for c in db.scalars(select(Category))}


def wardrobe(db: Session, user_id: uuid.UUID) -> list[Garment]:
    """Every garment the user owns (any availability), newest first."""
    cats = categories(db)
    items = db.scalars(
        select(WardrobeItem)
        .where(WardrobeItem.user_id == user_id)
        .order_by(WardrobeItem.created_at.desc())
    )
    return [to_garment(i, cats) for i in items]
