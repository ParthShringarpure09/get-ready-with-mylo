"""Basic wardrobe: everyday garments people can tick instead of photographing.

A fixed catalogue of plain basics (a white T-shirt, mid-blue jeans…), each in
a few common colours. Picking one creates an ordinary manual wardrobe item
whose attributes are written as the owner's own data (`user`), exactly like
hand-added garments, so search, filters and Mylo treat them the same way.

Each created item carries `basic_key` ("crew-tee:white"), so the catalogue
can show what you already own and never adds the same basic twice. The web
app draws a flat illustration from `basic_kind` instead of a photo.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from mylo_api.core.errors import ApiError
from mylo_api.jobs.garment_embedding import request_embedding
from mylo_api.models.category import Category
from mylo_api.models.wardrobe import WardrobeItem

BASICS_VERSION = "basics-v1"
ATTRS_VERSION = "garment-attrs-v1"


@dataclass(frozen=True)
class Colour:
    key: str
    name: str
    hex: str


@dataclass(frozen=True)
class Basic:
    key: str
    name: str  # without the colour: "crew-neck T-shirt"
    category: str  # leaf category name (taxonomy v1)
    kind: str  # illustration the web app draws
    fabric: str
    formality: int  # 1 (very casual) to 5 (formal)
    occasions: tuple[str, ...]
    seasons: tuple[str, ...]
    colours: tuple[Colour, ...]
    fit: str = "unisex"  # "men", "women" or "unisex": which basics list shows it


def _c(key: str, name: str, hex_: str) -> Colour:
    return Colour(key, name, hex_)


WHITE = _c("white", "white", "#f6f6f3")
BLACK = _c("black", "black", "#1f1f22")
GREY = _c("grey", "grey marl", "#a7a9ac")
CHARCOAL = _c("charcoal", "charcoal", "#3d3f44")
NAVY = _c("navy", "navy", "#1f2a44")
OLIVE = _c("olive", "olive", "#5f6347")
STONE = _c("stone", "stone", "#cbbd9f")
CREAM = _c("cream", "cream", "#eee6d3")
CAMEL = _c("camel", "camel", "#b98b5a")
BROWN = _c("brown", "brown", "#6b4428")
LIGHT_BLUE = _c("light-blue", "light blue", "#a9c4e2")
MID_BLUE = _c("mid-blue", "mid blue", "#5b7fa8")
INDIGO = _c("indigo", "dark indigo", "#26334f")
WASHED_BLACK = _c("black", "washed black", "#2b2b2e")
BLUSH = _c("blush", "blush pink", "#e9c6c3")
CHAMPAGNE = _c("champagne", "champagne", "#e3d0b3")
TAN = _c("tan", "tan", "#a8784a")

CASUAL = ("casual", "weekends")
ALL_YEAR = ("all year",)

CATALOGUE: tuple[Basic, ...] = (
    # Tops
    Basic("crew-tee", "crew-neck T-shirt", "T-shirts", "tshirt", "soft cotton jersey", 1,
          CASUAL, ALL_YEAR, (WHITE, BLACK, GREY, NAVY, OLIVE, STONE)),
    Basic("fitted-tee", "fitted T-shirt", "T-shirts", "tee-fitted", "stretch cotton jersey", 1,
          CASUAL, ALL_YEAR, (WHITE, BLACK, GREY, CREAM), fit="women"),
    Basic("cami", "camisole", "T-shirts", "cami", "silky satin look", 2,
          ("evenings out", "casual"), ("spring", "summer"), (BLACK, CREAM, CHAMPAGNE), fit="women"),
    Basic("polo", "polo shirt", "Polo shirts", "polo", "cotton piqué", 2,
          ("casual", "smart casual"), ("spring", "summer"), (WHITE, NAVY, BLACK), fit="men"),
    Basic("oxford", "oxford shirt", "Shirts", "shirt", "textured oxford cotton", 3,
          ("office", "smart casual"), ALL_YEAR, (WHITE, LIGHT_BLUE), fit="men"),
    Basic("blouse", "button-up blouse", "Shirts", "blouse", "soft crepe", 3,
          ("office", "smart casual"), ALL_YEAR, (WHITE, BLACK, BLUSH), fit="women"),
    Basic("crew-jumper", "crew-neck jumper", "Knitwear", "jumper", "fine-knit wool look", 3,
          ("office", "smart casual"), ("autumn", "winter"), (NAVY, GREY, BLACK, CREAM)),
    Basic("cardigan", "fine-knit cardigan", "Knitwear", "cardigan", "fine-knit wool look", 2,
          ("office", "casual"), ("autumn", "winter", "spring"), (CREAM, BLACK, GREY, CAMEL),
          fit="women"),
    Basic("hoodie", "hoodie", "Sweatshirts and hoodies", "hoodie", "brushed cotton fleece", 1,
          ("casual", "lounge", "gym"), ("autumn", "winter", "spring"), (GREY, BLACK, NAVY)),
    Basic("sweatshirt", "crew-neck sweatshirt", "Sweatshirts and hoodies", "sweatshirt",
          "brushed cotton fleece", 1, CASUAL, ("autumn", "winter", "spring"), (GREY, NAVY)),
    # Bottoms
    Basic("straight-jeans", "straight-leg jeans", "Jeans", "jeans", "rigid denim", 2,
          CASUAL, ALL_YEAR, (MID_BLUE, INDIGO, WASHED_BLACK, LIGHT_BLUE)),
    Basic("wide-jeans", "wide-leg jeans", "Jeans", "wide", "rigid denim", 2,
          CASUAL, ALL_YEAR, (LIGHT_BLUE, MID_BLUE, WASHED_BLACK), fit="women"),
    Basic("chinos", "chinos", "Trousers", "trousers", "cotton twill", 3,
          ("office", "smart casual"), ALL_YEAR, (STONE, NAVY, OLIVE, BLACK), fit="men"),
    Basic("wide-trousers", "wide-leg trousers", "Trousers", "wide", "fluid crepe", 4,
          ("office", "evenings out"), ALL_YEAR, (BLACK, CAMEL, CREAM), fit="women"),
    Basic("leggings", "leggings", "Trousers", "leggings", "matte stretch jersey", 1,
          ("gym", "lounge", "casual"), ALL_YEAR, (BLACK, CHARCOAL), fit="women"),
    Basic("joggers", "joggers", "Trousers", "joggers", "brushed cotton fleece", 1,
          ("lounge", "gym", "casual"), ALL_YEAR, (GREY, BLACK)),
    Basic("chino-shorts", "chino shorts", "Shorts", "shorts", "cotton twill", 1,
          CASUAL, ("summer",), (STONE, NAVY), fit="men"),
    Basic("midi-skirt", "midi skirt", "Skirts", "skirt", "fluid crepe", 3,
          ("office", "smart casual"), ALL_YEAR, (BLACK, CAMEL, NAVY), fit="women"),
    Basic("denim-skirt", "denim mini skirt", "Skirts", "skirt-mini", "washed denim", 2,
          CASUAL, ("spring", "summer"), (MID_BLUE, WASHED_BLACK), fit="women"),
    # Dresses
    Basic("tee-dress", "T-shirt dress", "Dresses", "dress-tee", "soft cotton jersey", 1,
          CASUAL, ("spring", "summer"), (BLACK, GREY, NAVY), fit="women"),
    Basic("slip-dress", "slip dress", "Dresses", "dress-slip", "silky satin look", 4,
          ("evenings out", "weddings"), ("spring", "summer"), (BLACK, CHAMPAGNE), fit="women"),
    # Outerwear
    Basic("denim-jacket", "denim jacket", "Jackets", "jacket", "washed denim", 2,
          CASUAL, ("spring", "autumn"), (MID_BLUE,)),
    Basic("puffer", "puffer jacket", "Jackets", "puffer", "quilted nylon", 2,
          ("casual", "commute"), ("winter",), (BLACK, NAVY)),
    Basic("overcoat", "wool overcoat", "Coats", "coat", "dense wool look", 4,
          ("office", "evenings out"), ("autumn", "winter"), (CHARCOAL, CAMEL)),
    Basic("trench", "trench coat", "Coats", "trench", "cotton gabardine", 4,
          ("office", "smart casual"), ("spring", "autumn"), (STONE, BLACK), fit="women"),
    # Footwear
    Basic("trainers", "leather trainers", "Trainers", "trainers", "smooth leather", 2,
          CASUAL, ALL_YEAR, (WHITE, BLACK)),
    Basic("chelsea-boots", "Chelsea boots", "Boots", "boots", "suede look", 3,
          ("smart casual", "evenings out"), ("autumn", "winter"), (BROWN, BLACK), fit="men"),
    Basic("ankle-boots", "heeled ankle boots", "Boots", "boots-heel", "smooth leather", 3,
          ("smart casual", "evenings out"), ("autumn", "winter"), (BLACK, BROWN), fit="women"),
    Basic("derby-shoes", "Derby shoes", "Formal shoes", "shoes", "polished leather", 5,
          ("office", "weddings", "interviews"), ALL_YEAR, (BLACK, BROWN), fit="men"),
    Basic("slides", "slide sandals", "Sandals", "sandals", "smooth leather", 1,
          CASUAL, ("summer",), (BLACK, TAN)),
    # Accessories
    Basic("belt", "leather belt", "Belts", "belt", "smooth leather", 3,
          ("office", "smart casual"), ALL_YEAR, (BLACK, BROWN)),
    Basic("tote", "leather tote bag", "Bags", "tote", "smooth leather", 3,
          ("office", "casual"), ALL_YEAR, (BLACK, CAMEL, BROWN), fit="women"),
)  # fmt: skip

_BY_KEY = {b.key: b for b in CATALOGUE}

# Drawing for garments added without a photo (receipts), by leaf category.
KIND_BY_CATEGORY: dict[str, str] = {
    "T-shirts": "tshirt", "Shirts": "shirt", "Polo shirts": "polo", "Knitwear": "jumper",
    "Sweatshirts and hoodies": "hoodie", "Trousers": "trousers", "Jeans": "jeans",
    "Shorts": "shorts", "Skirts": "skirt", "Suit jackets and blazers": "coat",
    "Suit trousers": "trousers", "Dresses": "dress-tee", "Coats": "coat", "Jackets": "jacket",
    "Formal shoes": "shoes", "Trainers": "trainers", "Boots": "boots", "Sandals": "sandals",
    "Belts": "belt", "Bags": "tote",
}  # fmt: skip
MAX_PICKS = 60


def title(basic: Basic, colour: Colour) -> str:
    text = f"{colour.name} {basic.name}"
    return text[0].upper() + text[1:]


def attributes(basic: Basic, colour: Colour) -> dict[str, Any]:
    return {
        "schema_version": ATTRS_VERSION,
        "basic_key": f"{basic.key}:{colour.key}",
        "basic_kind": basic.kind,
        # Chosen by the owner, not seen by AI: stored as their own data.
        "user": {
            "primary_colour": {"name": colour.name, "hex": colour.hex},
            "pattern": {"value": "solid"},
            "fabric_appearance": {"value": basic.fabric},
            "formality": {"level": basic.formality},
            "occasions": list(basic.occasions),
            "seasons": list(basic.seasons),
            "descriptions": {"short": f"Plain {colour.name} {basic.name}."},
        },
        "provenance": {"source": "basics", "basics_version": BASICS_VERSION},
    }


def leaf_ids(db: Session) -> dict[str, tuple[uuid.UUID, str]]:
    """Leaf category name -> (id, parent name)."""
    parent = select(Category.id, Category.name).where(Category.parent_id.is_(None)).subquery()
    rows = db.execute(
        select(Category.name, Category.id, parent.c.name)
        .join(parent, Category.parent_id == parent.c.id)
        .where(Category.taxonomy_version == "v1")
    ).all()
    return {name: (cid, group) for name, cid, group in rows}


def _owned_keys(db: Session, owner_id: uuid.UUID) -> set[str]:
    rows = db.scalars(
        select(WardrobeItem.attributes["basic_key"].astext).where(
            WardrobeItem.user_id == owner_id,
            WardrobeItem.attributes["basic_key"].astext.is_not(None),
        )
    )
    return set(rows)


def catalogue(db: Session, owner_id: uuid.UUID) -> list[dict[str, Any]]:
    leaf = leaf_ids(db)
    owned = _owned_keys(db, owner_id)
    out = []
    for b in CATALOGUE:
        cid, group = leaf[b.category]
        out.append({
            "key": b.key,
            "name": b.name[0].upper() + b.name[1:],
            "group": group,
            "category_id": cid,
            "category": b.category,
            "kind": b.kind,
            "fit": b.fit,
            "colours": [
                {
                    "key": c.key, "name": c.name, "hex": c.hex, "title": title(b, c),
                    "owned": f"{b.key}:{c.key}" in owned,
                }
                for c in b.colours
            ],
        })  # fmt: skip
    return out


def add(
    db: Session, owner_id: uuid.UUID, picks: list[tuple[str, str]]
) -> tuple[list[WardrobeItem], int]:
    """Create one item per (basic, colour) pick. Unknown picks are an error;
    ones already owned (or repeated) are skipped. Returns (created, skipped)."""
    resolved: list[tuple[Basic, Colour]] = []
    for basic_key, colour_key in picks:
        basic = _BY_KEY.get(basic_key)
        colour = next((c for c in basic.colours if c.key == colour_key), None) if basic else None
        if basic is None or colour is None:
            raise ApiError(422, "validation_error", f"Unknown basic: {basic_key}:{colour_key}.")
        resolved.append((basic, colour))

    leaf = leaf_ids(db)
    owned = _owned_keys(db, owner_id)
    created: list[WardrobeItem] = []
    skipped = 0
    for basic, colour in resolved:
        key = f"{basic.key}:{colour.key}"
        if key in owned:
            skipped += 1
            continue
        owned.add(key)
        item = WardrobeItem(
            user_id=owner_id,
            category_id=leaf[basic.category][0],
            title=title(basic, colour),
            attributes=attributes(basic, colour),
            availability_status="AVAILABLE",
            source="MANUAL",
        )
        db.add(item)
        created.append(item)
    db.flush()
    for item in created:
        request_embedding(db, user_id=owner_id, item_id=item.id)
    db.commit()
    for item in created:
        db.refresh(item)
    return created, skipped
