"""The text a garment is searched and embedded by.

Built deterministically from the item's title, category and attributes, with
user corrections taking precedence over AI output. Only `observed` or
user-given facts describe the garment's look; `inferred` styling context
(occasions, seasons, formality) is included because people search by it,
and labelled as such in the AI's own styling description.
"""

from __future__ import annotations

from typing import Any

MAX_CHARS = 4000

_LOOK_FIELDS = (
    "primary_colour",
    "pattern",
    "fabric_appearance",
    "lapel",
    "collar",
    "neckline",
    "sleeve_length",
    "heel_height",
    "closure",
    "buttons",
    "pockets",
    "fit",
)


def _value(field: str, ai: dict[str, Any], user: dict[str, Any]) -> str | None:
    if field in user:
        u = user[field]
        if isinstance(u, dict):
            return u.get("value") or u.get("name")
        return str(u) if u not in (None, "") else None
    a = ai.get(field)
    if isinstance(a, dict) and a.get("basis") in ("observed", "inferred"):
        return a.get("value") or a.get("name")
    return None


def _list(field: str, ai: dict[str, Any], user: dict[str, Any]) -> list[str]:
    raw = user.get(field, ai.get(field)) or []
    return [str(v) for v in raw] if isinstance(raw, list) else [str(raw)]


def build_search_text(title: str, category: str | None, attributes: dict[str, Any]) -> str:
    ai = attributes.get("ai") or {}
    user = attributes.get("user") or {}
    if not ai and not user:  # hand-entered items: attributes are free-form
        user = {k: v for k, v in attributes.items() if k not in ("schema_version", "provenance")}

    parts = [title]
    if category:
        parts.append(category)
    for field in _LOOK_FIELDS:
        value = _value(field, ai, user)
        if value:
            parts.append(f"{field.replace('_', ' ')}: {value}")
    for field in ("details", "occasions", "seasons"):
        values = _list(field, ai, user)
        if values:
            parts.append(f"{field}: {', '.join(values)}")
    formality = user.get("formality") or ai.get("formality") or {}
    if isinstance(formality, dict) and formality.get("level"):
        parts.append(f"formality {formality['level']} of 5")
    descriptions = {**(ai.get("descriptions") or {}), **(user.get("descriptions") or {})}
    for key in ("short", "visual", "styling"):
        if descriptions.get(key):
            parts.append(str(descriptions[key]))
    for key, value in user.items():  # any other user-entered facts
        if key not in (
            *_LOOK_FIELDS,
            "details",
            "occasions",
            "seasons",
            "formality",
            "descriptions",
        ) and isinstance(value, (str, int, float)):
            parts.append(f"{key.replace('_', ' ')}: {value}")
    return ". ".join(p.strip() for p in parts if str(p).strip())[:MAX_CHARS]
