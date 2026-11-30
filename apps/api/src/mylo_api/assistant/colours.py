"""Colour families: "black", "navy", "olive"… from a garment's colour.

Questions like "do I have a black T-shirt?" need an exact answer, so the
family is decided by fixed rules, not by a model:

1. Family words in the colour *name* win ("jet black" -> black). The name is
   the analysis' (or the user's) judgement of the colour, which survives
   lighting better than pixels. A name can give several families: "olive
   grey" is both olive and grey, so it is found by either question; the
   last word is the main one ("blue-grey" -> grey). "Navy blue" is navy.
2. Otherwise the hex is matched to the nearest reference colour by CIEDE2000.
"""

from __future__ import annotations

import re
from typing import Any

from mylo_api.intelligence.fidelity import delta_e_2000, hex_to_lab

FAMILIES = (
    "black", "white", "cream", "beige", "brown", "grey", "navy", "blue", "teal",
    "green", "olive", "yellow", "orange", "red", "burgundy", "pink", "purple",
    "gold", "silver", "multicolour",
)  # fmt: skip

# Words in colour names -> family. Order of appearance decides (last wins).
_WORDS: dict[str, str] = {
    "black": "black", "jet": "black", "ebony": "black",
    "white": "white", "ivory": "cream", "ecru": "cream", "cream": "cream", "off-white": "cream",
    "beige": "beige", "stone": "beige", "sand": "beige", "taupe": "beige", "camel": "beige",
    "khaki": "beige", "nude": "beige", "champagne": "beige", "blush": "pink",
    "brown": "brown", "chocolate": "brown", "tan": "brown", "cognac": "brown", "rust": "orange",
    "tortoiseshell": "brown", "mocha": "brown", "coffee": "brown",
    "grey": "grey", "gray": "grey", "charcoal": "grey", "slate": "grey", "marl": "grey",
    "navy": "navy", "indigo": "navy", "midnight": "navy",
    "blue": "blue", "denim": "blue", "cobalt": "blue", "sky": "blue", "royal": "blue",
    "teal": "teal", "turquoise": "teal", "aqua": "teal",
    "green": "green", "emerald": "green", "mint": "green", "sage": "green", "forest": "green",
    "olive": "olive", "khaki-green": "olive", "army": "olive",
    "yellow": "yellow", "mustard": "yellow", "lemon": "yellow",
    "orange": "orange", "coral": "orange", "peach": "orange", "terracotta": "orange",
    "red": "red", "scarlet": "red", "crimson": "red",
    "burgundy": "burgundy", "maroon": "burgundy", "wine": "burgundy", "oxblood": "burgundy",
    "pink": "pink", "rose": "pink", "fuchsia": "pink", "magenta": "pink",
    "purple": "purple", "lilac": "purple", "lavender": "purple", "violet": "purple",
    "plum": "purple",
    "gold": "gold", "silver": "silver", "steel": "silver",
    "multicoloured": "multicolour", "multicolour": "multicolour",
    "multi": "multicolour",
}  # fmt: skip

# Reference colours (several per family) for names without a family word.
_REFERENCES: list[tuple[str, str]] = [
    ("black", "#141414"), ("black", "#262626"),
    ("white", "#f7f7f5"), ("cream", "#efe6d2"), ("beige", "#d8c3a5"), ("beige", "#c2ab8a"),
    ("brown", "#6b4226"), ("brown", "#8b5a2b"), ("brown", "#3f2a1d"),
    ("grey", "#8c8c8c"), ("grey", "#c4c6c8"), ("grey", "#4a4a4c"),
    ("navy", "#1f2a44"), ("navy", "#262b3b"),
    ("blue", "#2f5fa8"), ("blue", "#9ec3e6"), ("blue", "#56708a"),
    ("teal", "#1f7a7a"), ("green", "#2e7d32"), ("green", "#9cc5a1"),
    ("olive", "#6b6b3a"), ("olive", "#5d6152"),
    ("yellow", "#e8c547"), ("orange", "#e07b28"), ("red", "#c0392b"),
    ("burgundy", "#6d1f2b"), ("pink", "#e8a0b4"), ("pink", "#e3d2c4"), ("purple", "#6a4c93"),
]  # fmt: skip
_REF_LAB = [(family, hex_to_lab(h)) for family, h in _REFERENCES]
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def families_from_name(name: str | None) -> list[str]:
    """Families named in a colour name, main (last) one first."""
    if not name:
        return []
    text = name.lower()
    if re.search(r"\bnavy\b", text):
        text = re.sub(r"\bnavy[ -]blue\b", "navy", text)
    found: list[str] = []
    for word in re.findall(r"[a-z]+(?:-[a-z]+)?", text):
        parts = [word] if word in _WORDS else word.split("-")
        for part in parts:
            family = _WORDS.get(part)
            if family:
                if family in found:
                    found.remove(family)
                found.append(family)
    return list(reversed(found))


def family_from_hex(hex_colour: str | None) -> str | None:
    if not hex_colour or not _HEX.match(hex_colour):
        return None
    lab = hex_to_lab(hex_colour)
    return min(_REF_LAB, key=lambda ref: delta_e_2000(lab, ref[1]))[0]


def garment_colour(attributes: dict[str, Any]) -> dict[str, Any]:
    """The garment's colour as shown to the user, with its family.
    User corrections win over AI output; flat (seed/manual) items have only `user`."""
    user = attributes.get("user") or {}
    ai = attributes.get("ai") or {}
    colour = user.get("primary_colour") or ai.get("primary_colour") or {}
    if not isinstance(colour, dict):
        colour = {"name": str(colour)}
    name, hex_ = colour.get("name"), colour.get("hex")
    families = families_from_name(name)
    if not families and (from_hex := family_from_hex(hex_)):
        families = [from_hex]
    return {"name": name or hex_, "hex": hex_, "families": families}


def reference_hex(family: str) -> str | None:
    """A representative hex for a colour family (for colours set by name)."""
    return next((h for f, h in _REFERENCES if f == family), None)
