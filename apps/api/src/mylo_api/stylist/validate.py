"""Deterministic outfit validation: the last word before anything is shown.

No model is involved. An outfit passes only if every garment exists, belongs
to this user and may be used; the slots make a wearable outfit; it suits the
weather; and the user's hard rules hold. Errors make the outfit invalid;
warnings are honest notes shown alongside a valid outfit (for example a heel
height that couldn't be seen).
"""

from __future__ import annotations

import uuid
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from mylo_api.stylist.garments import LAYERING_TOPS, SLOTS, Garment
from mylo_api.stylist.rules import StyleRules

MAX_PER_SLOT = {
    "top": 2,
    "bottom": 1,
    "one_piece": 1,
    "outer": 1,
    "shoes": 1,
    "bag": 1,
    "accessory": 3,
}
COLD_C = 10.0  # at or below: an outer layer if one is owned
VERY_COLD_C = 5.0  # at or below: no shorts or sandals
HOT_C = 24.0  # at or above: no coats
WET_PROBABILITY = 50  # %: no sandals


@dataclass
class Problem:
    code: str
    message: str
    slot: str | None = None
    item_id: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {k: v for k, v in self.__dict__.items() if v is not None}


@dataclass
class Validation:
    errors: list[Problem] = field(default_factory=list)
    warnings: list[Problem] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    def error(self, code: str, message: str, slot=None, item_id=None) -> None:
        self.errors.append(Problem(code, message, slot, item_id))

    def warn(self, code: str, message: str, slot=None, item_id=None) -> None:
        self.warnings.append(Problem(code, message, slot, item_id))


@dataclass
class Weather:
    """The forecast for the occasion, if one was looked up."""

    feels_like_c: float | None = None
    precip_probability: int | None = None
    precip_mm: float | None = None

    @property
    def wet(self) -> bool:
        return (self.precip_probability or 0) >= WET_PROBABILITY or (self.precip_mm or 0) >= 0.5


def allowed(
    g: Garment, rules: StyleRules, excluded: set[str], allow_unavailable: set[str]
) -> str | None:
    """Why this garment can't be used at all, or None if it can."""
    if g.availability == "RETIRED":
        return "retired"
    if str(g.id) in excluded or str(g.id) in rules.excluded_items:
        return "excluded"
    if g.availability != "AVAILABLE" and str(g.id) not in allow_unavailable:
        return "unavailable"
    return None


def heel_ok(g: Garment, rules: StyleRules) -> bool | None:
    """True within the heel limit, False over it, None if the height is unknown."""
    if rules.max_heel_cm is None or g.role != "shoes":
        return True
    if g.heel_max_cm is None:
        return None
    return g.heel_max_cm <= rules.max_heel_cm + 0.01


def blocked_reason(
    g: Garment, rules: StyleRules, excluded: set[str], allow: set[str]
) -> str | None:
    return blocked(g, rules, excluded, allow)[0]


def blocked(
    g: Garment, rules: StyleRules, excluded: set[str], allow: set[str]
) -> tuple[str | None, str | None]:
    """(reason, detail in words) if this garment can't be used, else (None, None).
    Details read after "<garment> is ...": "in the laundry", "over your 5 cm heel limit"."""
    why = allowed(g, rules, excluded, allow)
    if why == "unavailable":
        return why, "in the laundry" if g.availability == "IN_LAUNDRY" else "stored away"
    if why == "excluded":
        return why, "ruled out for this look"
    if why:
        return why, None
    ok = heel_ok(g, rules)
    if ok is False:
        return "rule", f"over your {rules.max_heel_cm:g} cm heel limit"
    if ok is None and g.category == "Heels":
        limit = f"{rules.max_heel_cm:g} cm"
        return (
            "uncertain",
            f"of unknown heel height, so I can't check it against your {limit} limit",
        )
    if rules.cover_arms and g.bare_arms is True:
        return "rule", "bare-armed, and you like your arms covered"
    if rules.avoid_colours and set(g.families) & set(rules.avoid_colours):
        return "rule", "a colour you avoid"
    return None, None


def validate(
    outfit: list[dict[str, str]],
    owned: dict[str, Garment],
    rules: StyleRules,
    weather: Weather | None = None,
    excluded: set[str] | None = None,
    allow_unavailable: set[str] | None = None,
) -> Validation:
    """`outfit`: [{"slot": "top", "item_id": "<uuid>"}, ...]. `owned`: this
    user's garments by id (str). Nothing else counts as owned."""
    v = Validation()
    excluded = excluded or set()
    allow_unavailable = allow_unavailable or set()
    if not outfit:
        v.error("empty", "The outfit has no garments.")
        return v

    picked: list[tuple[str, Garment]] = []
    seen: set[str] = set()
    for entry in outfit:
        slot, raw = entry.get("slot"), str(entry.get("item_id", ""))
        if slot not in SLOTS:
            v.error("bad_slot", f"Unknown slot {slot!r}.", slot=slot, item_id=raw)
            continue
        try:
            key = str(uuid.UUID(raw))
        except ValueError:
            v.error("not_owned", "Not a garment id.", slot=slot, item_id=raw)
            continue
        g = owned.get(key)
        if g is None:  # another user's, deleted, or made up: all the same here
            v.error("not_owned", "That garment isn't in this wardrobe.", slot=slot, item_id=key)
            continue
        if key in seen:
            v.error("duplicate", f"{g.title} is used twice.", slot=slot, item_id=key)
            continue
        seen.add(key)
        if g.role != slot:
            v.error("wrong_slot", f"{g.title} ({g.category}) isn't a {slot}.", slot, key)
            continue
        why = allowed(g, rules, excluded, allow_unavailable)
        if why == "retired":
            v.error("retired", f"{g.title} is retired.", slot, key)
        elif why == "excluded":
            v.error("excluded", f"{g.title} was ruled out.", slot, key)
        elif why == "unavailable":
            where = g.availability.replace("_", " ").lower()
            v.error("unavailable", f"{g.title} is {where}.", slot, key)
        picked.append((slot, g))

    counts = Counter(slot for slot, _ in picked)
    for slot, n in counts.items():
        if n > MAX_PER_SLOT[slot]:
            v.error("too_many", f"Too many in {slot} ({n}).", slot=slot)
    has = lambda slot: counts.get(slot, 0) > 0  # noqa: E731
    if has("one_piece") and has("bottom"):
        v.error("structure", "A dress or jumpsuit doesn't go with separate bottoms.")
    if has("one_piece"):
        for slot, g in picked:
            if slot == "top" and g.category not in LAYERING_TOPS:
                v.error("structure", f"{g.title} can't be worn over a dress.", slot, str(g.id))
    elif not (has("top") and has("bottom")):
        v.error("structure", "An outfit needs a top and a bottom, or a dress or jumpsuit.")
    if counts.get("top", 0) == 2:
        layers = [g for s, g in picked if s == "top"]
        if not any(g.category in LAYERING_TOPS for g in layers):
            v.error("structure", "Two tops only work when one is a layer (a jumper, a waistcoat).")

    # Hard rules from the user's profile.
    for slot, g in picked:
        ok = heel_ok(g, rules)
        if ok is False:
            v.error(
                "rule_heel",
                f"{g.title} is over your {rules.max_heel_cm:g} cm heel limit.",
                slot,
                str(g.id),
            )
        elif ok is None:
            if g.category == "Heels":
                v.error(
                    "rule_heel_unknown",
                    f"{g.title}'s heel height isn't known, so it can't be checked against "
                    f"your {rules.max_heel_cm:g} cm limit.",
                    slot,
                    str(g.id),
                )
            else:
                v.warn(
                    "heel_unknown",
                    f"Check {g.title}'s heel is under {rules.max_heel_cm:g} cm.",
                    slot,
                    str(g.id),
                )
        if rules.avoid_colours and set(g.families) & set(rules.avoid_colours):
            v.error("rule_colour", f"{g.title} is a colour you avoid.", slot, str(g.id))
    if rules.cover_arms:
        # Strict: a bare-armed top isn't used even under a jacket (it may
        # come off). Unknown sleeves are a note, not a failure.
        for slot, g in picked:
            bare = g.bare_arms
            if bare is True:
                v.error("rule_arms", f"{g.title} leaves your arms bare.", slot, str(g.id))
            elif bare is None and slot in ("top", "one_piece"):
                v.warn(
                    "arms_unknown", f"Check {g.title}'s sleeves cover your arms.", slot, str(g.id)
                )

    # Weather.
    if weather and weather.feels_like_c is not None:
        t = weather.feels_like_c
        owns_outer = any(
            g.role == "outer" and allowed(g, rules, excluded, allow_unavailable) is None
            for g in owned.values()
        )
        if t <= COLD_C and not has("outer"):
            if owns_outer:
                v.error("weather_cold", f"It'll feel like {t:.0f}°C: it needs a coat or jacket.")
            else:
                v.warn("weather_cold", f"It'll feel like {t:.0f}°C and there's no coat to add.")
        for slot, g in picked:
            if t <= VERY_COLD_C and g.category in ("Shorts", "Sandals"):
                v.error("weather_cold", f"{g.title} is too cold for {t:.0f}°C.", slot, str(g.id))
            if t >= HOT_C and g.category == "Coats":
                v.error("weather_hot", f"{g.title} is too warm for {t:.0f}°C.", slot, str(g.id))
    if weather and weather.wet:
        for slot, g in picked:
            if g.category == "Sandals":
                v.error(
                    "weather_wet", f"{g.title} would get soaked: rain is likely.", slot, str(g.id)
                )
    return v
