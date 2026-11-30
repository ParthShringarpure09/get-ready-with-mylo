"""Structured output the vision model must return (OpenAI Structured Outputs).

Design rules (see docs/architecture/garment-capture.md):
- Every descriptive attribute carries a `basis`: `observed` (visible in the
  photo), `inferred` (reasoned, e.g. formality) or `unknown` (value null).
- No numeric confidence: model-reported confidence is not calibrated.
- `category` must be one of our v1 leaf categories, so mapping is exact.

The schema avoids keywords Structured Outputs' strict mode rejects
(min/max, formats); ranges are checked after parsing in `validate()`.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

ANALYSIS_SCHEMA_VERSION = "garment-analysis-v4"  # v2: is_main_subject; v3: short_name;
# v4: heel_height, categories "Tops and blouses" and "Heels"

# Must match the v1 leaf categories seeded by migration 4c2e9a7b1d05
# (enforced by tests/test_intelligence_unit.py).
LeafCategory = Literal[
    "T-shirts",
    "Shirts",
    "Polo shirts",
    "Tops and blouses",
    "Knitwear",
    "Sweatshirts and hoodies",
    "Trousers",
    "Jeans",
    "Shorts",
    "Skirts",
    "Suit jackets and blazers",
    "Waistcoats",
    "Suit trousers",
    "Dresses",
    "Jumpsuits",
    "Coats",
    "Jackets",
    "Formal shoes",
    "Heels",
    "Trainers",
    "Boots",
    "Sandals",
    "Ties",
    "Belts",
    "Bags",
    "Hats",
    "Scarves",
    "Jewellery",
    "Watches",
    "Sunglasses",
]

Basis = Literal["observed", "inferred", "unknown"]

# Heel height bands the analysis may report, with their upper bound in cm.
# A style rule such as "heels up to 5 cm" accepts a band only if its upper
# bound fits; the owner can also enter an exact height on the garment page.
HEEL_BANDS_CM = {"flat": 1.5, "low": 4.5, "mid": 8.0, "high": 15.0}
Visibility = Literal["full", "mostly", "partial", "minimal"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Attr(_Strict):
    value: str | None
    basis: Basis


class Colour(_Strict):
    name: str | None
    hex: str | None
    basis: Basis


class Box(_Strict):
    """Normalised to the image: 0-1, origin top-left."""

    x: float
    y: float
    w: float
    h: float


class Formality(_Strict):
    level: int | None  # 1 casual ... 5 black tie
    basis: Basis


class Descriptions(_Strict):
    short: str
    visual: str  # observed facts only
    construction: str  # observed facts only; say "not visible" for hidden parts
    styling: str  # may use inferred information


class Garment(_Strict):
    name: str
    # What a person would call it: colour + garment, 2-4 words ("Navy blazer").
    short_name: str
    category: LeafCategory
    is_accessory: bool
    # False for incidental items: worn by someone at the edge of the frame
    # (the photographer's feet or legs), or in the background. These are
    # not catalogued.
    is_main_subject: bool
    bbox: Box
    visibility: Visibility
    cut_off_by_frame: bool
    occluded_by: list[str]
    primary_colour: Colour
    secondary_colours: list[Colour]
    pattern: Attr
    fabric_appearance: Attr
    lapel: Attr
    collar: Attr
    neckline: Attr
    sleeve_length: Attr
    # Shoes only: "flat", "low", "mid" or "high" (see HEEL_BANDS_CM).
    heel_height: Attr
    closure: Attr
    buttons: Attr
    pockets: Attr
    fit: Attr
    details: list[str]
    formality: Formality
    occasions: list[str]
    seasons: list[str]
    descriptions: Descriptions


class GarmentAnalysis(_Strict):
    garments: list[Garment]
    image_notes: str  # lighting, angle, anything limiting the analysis

    def validate_ranges(self) -> list[str]:
        """Checks strict mode can't express. Returns problems (empty = fine)."""
        problems = []
        for i, g in enumerate(self.garments):
            b = g.bbox
            if not all(0 <= v <= 1 for v in (b.x, b.y, b.w, b.h)) or b.w <= 0 or b.h <= 0:
                problems.append(f"garment {i}: bbox outside 0-1")
            lvl = g.formality.level
            if lvl is not None and not 1 <= lvl <= 5:
                problems.append(f"garment {i}: formality {lvl} outside 1-5")
            for attr in (g.pattern, g.fabric_appearance, g.lapel, g.collar, g.buttons):
                if attr.basis == "unknown" and attr.value is not None:
                    attr.value = None  # normalise rather than reject
            h = g.heel_height
            if h.value is not None and h.value.lower() not in HEEL_BANDS_CM:
                h.value, h.basis = None, "unknown"  # an unusable answer is unknown
        return problems
