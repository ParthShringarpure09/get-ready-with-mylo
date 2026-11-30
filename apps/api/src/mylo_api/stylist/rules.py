"""The user's style rules and learned preferences, kept in
`preference_profiles` with history (a change closes the old row).

- Rules the user states (USER_STATED) are **hard limits**: the validator
  enforces them. `max_heel_cm`, `cover_arms`, `avoid_colours`,
  `excluded_items`, and free-text `style_notes` (a soft hint for the brief).
- Preferences learned from behaviour (INFERRED, with a confidence) are
  **soft**: they only nudge the brief and retrieval. Never mixed up with the
  user's own rules.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from mylo_api.models.preference import PreferenceProfile

RULE_KEYS = ("max_heel_cm", "cover_arms", "avoid_colours", "excluded_items", "style_notes")
INFERRED_PREFIX = "inferred:"


@dataclass
class StyleRules:
    max_heel_cm: float | None = None
    cover_arms: bool = False
    avoid_colours: list[str] = field(default_factory=list)  # colour families
    excluded_items: list[str] = field(default_factory=list)  # garment ids, never used
    style_notes: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "max_heel_cm": self.max_heel_cm,
            "cover_arms": self.cover_arms,
            "avoid_colours": self.avoid_colours,
            "excluded_items": self.excluded_items,
            "style_notes": self.style_notes,
        }

    def hard_limits_text(self) -> list[str]:
        out = []
        if self.max_heel_cm is not None:
            out.append(f"Heels no higher than {self.max_heel_cm:g} cm.")
        if self.cover_arms:
            out.append("Arms covered (no sleeveless or short-sleeved tops on their own).")
        if self.avoid_colours:
            out.append("Avoid these colours: " + ", ".join(self.avoid_colours) + ".")
        return out


def _current(db: Session, user_id: uuid.UUID) -> list[PreferenceProfile]:
    return list(
        db.scalars(
            select(PreferenceProfile).where(
                PreferenceProfile.user_id == user_id, PreferenceProfile.effective_to.is_(None)
            )
        )
    )


def load(db: Session, user_id: uuid.UUID) -> StyleRules:
    rules = StyleRules()
    for p in _current(db, user_id):
        if p.provenance != "USER_STATED" or p.preference_key not in RULE_KEYS:
            continue
        v = (p.value or {}).get("value")
        if p.preference_key == "max_heel_cm" and isinstance(v, int | float):
            rules.max_heel_cm = float(v)
        elif p.preference_key == "cover_arms":
            rules.cover_arms = bool(v)
        elif p.preference_key == "avoid_colours" and isinstance(v, list):
            rules.avoid_colours = [str(x) for x in v]
        elif p.preference_key == "excluded_items" and isinstance(v, list):
            rules.excluded_items = [str(x) for x in v]
        elif p.preference_key == "style_notes" and isinstance(v, str):
            rules.style_notes = v
    return rules


def _set(
    db: Session,
    user_id: uuid.UUID,
    key: str,
    value: Any,
    provenance: str,
    confidence: float | None,
) -> None:
    """Close the current row (if the value changed) and open a new one."""
    now = datetime.now(UTC)
    current = db.scalar(
        select(PreferenceProfile).where(
            PreferenceProfile.user_id == user_id,
            PreferenceProfile.preference_key == key,
            PreferenceProfile.effective_to.is_(None),
        )
    )
    if current is not None:
        if current.value == {"value": value} and current.confidence == confidence:
            return
        current.effective_to = now
        db.flush()
    if value in (None, [], "") or (value is False and key == "cover_arms"):
        return  # cleared: history kept, nothing current
    db.add(
        PreferenceProfile(
            user_id=user_id,
            preference_key=key,
            value={"value": value},
            provenance=provenance,
            confidence=confidence,
            effective_from=now,
        )
    )
    db.flush()


def save(db: Session, user_id: uuid.UUID, rules: StyleRules) -> StyleRules:
    for key, value in rules.as_dict().items():
        _set(db, user_id, key, value, "USER_STATED", 1.0)
    return load(db, user_id)


def inferred(db: Session, user_id: uuid.UUID) -> dict[str, dict[str, Any]]:
    """Learned preferences: {"colour:navy": {"value": ..., "confidence": 0.6}}."""
    return {
        p.preference_key.removeprefix(INFERRED_PREFIX): {
            "value": (p.value or {}).get("value"),
            "confidence": float(p.confidence) if p.confidence is not None else None,
        }
        for p in _current(db, user_id)
        if p.provenance == "INFERRED" and p.preference_key.startswith(INFERRED_PREFIX)
    }


def set_inferred(db: Session, user_id: uuid.UUID, key: str, value: Any, confidence: float) -> None:
    _set(
        db, user_id, INFERRED_PREFIX + key, value, "INFERRED", round(min(max(confidence, 0), 1), 3)
    )
