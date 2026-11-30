"""Wardrobes for stylist tests, added through the API like a user would."""

from __future__ import annotations

from typing import Any

from api_helpers import API

# (title, category, colour name, hex, extra facts)
DATE_WARDROBE: list[tuple[str, str, str, str, dict[str, Any]]] = [
    (
        "Cream cashmere jumper",
        "Knitwear",
        "cream",
        "#efe6d6",
        {"formality": 3, "sleeve_length": "long"},
    ),
    (
        "Camel knit polo",
        "Polo shirts",
        "camel",
        "#b98a5a",
        {"formality": 3, "sleeve_length": "long"},
    ),
    ("White oxford shirt", "Shirts", "white", "#f6f6f2", {"formality": 3, "sleeve_length": "long"}),
    ("Chocolate wool trousers", "Trousers", "chocolate", "#4a3326", {"formality": 4}),
    ("Dark indigo jeans", "Jeans", "indigo", "#1f2a44", {"formality": 2}),
    (
        "Navy wool overcoat",
        "Coats",
        "navy",
        "#1d2536",
        {"formality": 4, "seasons": ["winter", "autumn"]},
    ),
    ("Tan suede chelsea boots", "Boots", "tan", "#a77a52", {"formality": 3, "heel_height": "low"}),
    ("White leather trainers", "Trainers", "white", "#f2f2f0", {"formality": 1}),
    ("Brown leather belt", "Belts", "brown", "#5a3b26", {"formality": 3}),
]

GIRLS_WARDROBE: list[tuple[str, str, str, str, dict[str, Any]]] = [
    (
        "Black long-sleeve bodysuit",
        "Tops and blouses",
        "black",
        "#151515",
        {"formality": 3, "sleeve_length": "long"},
    ),
    (
        "Plum satin camisole",
        "Tops and blouses",
        "plum",
        "#5b2a4a",
        {"formality": 3, "sleeve_length": "sleeveless"},
    ),
    ("Black leather-look trousers", "Trousers", "black", "#121212", {"formality": 3}),
    ("Black midi skirt", "Skirts", "black", "#141414", {"formality": 3}),
    ("Black cropped blazer", "Suit jackets and blazers", "black", "#161616", {"formality": 4}),
    ("Black block-heel ankle boots", "Boots", "black", "#111111", {"heel_height_cm": 4}),
    ("Black stiletto heels", "Heels", "black", "#101010", {"heel_height": "high"}),
    ("Silver crossbody bag", "Bags", "silver", "#c0c0c4", {"formality": 3}),
    ("Gold hoop earrings", "Jewellery", "gold", "#c9a44c", {}),
]


def add(me, title: str, category: str, colour: str, hex_: str, facts: dict[str, Any], **kw) -> str:
    cats = me.client.get(f"{API}/categories").json()
    cat = next(c["id"] for c in cats if c["name"] == category and c["is_leaf"])
    user: dict[str, Any] = {"primary_colour": {"name": colour, "hex": hex_}, **facts}
    body = {"title": title, "category_id": cat, "attributes": {"user": user}, **kw}
    r = me.client.post(f"{API}/wardrobe/items", json=body)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def fill(me, rows) -> dict[str, str]:
    """Add every garment; returns {title: id}."""
    return {row[0]: add(me, *row) for row in rows}
