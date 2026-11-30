"""Find garments for each slot of a brief, in the user's own wardrobe only.

Progressive fallbacks, best first:

1. exact            the brief's first category, in one of its colours
2. adjacent_garment same colour, a neighbouring garment (coat -> jacket)
3. adjacent_colour  same role and kind of garment, a neighbouring colour
4. rebalanced       anything that can fill the slot; the palette rebalances
5. gap              nothing usable: flagged, never padded

Garments that would have matched but can't be used are reported with the
reason, kept apart: `unavailable` (laundry, stored away), `excluded` (the
user ruled it out), `rule` (breaks a hard rule), `uncertain` (a fact the
rule needs isn't known, like a heel height). "Not owned" is simply the gap.

Ranking within a level: meaning (pgvector cosine between the slot's target
and each garment's text vector, when available), formality, season, learned
preferences. For "another look", garments from the previous look go after
every alternative.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from mylo_api.stylist.garments import Garment
from mylo_api.stylist.rules import StyleRules
from mylo_api.stylist.validate import allowed, heel_ok

LEVELS = ("exact", "adjacent_garment", "adjacent_colour", "rebalanced")
PER_SLOT = 5
NEUTRALS = {"black", "white", "cream", "beige", "grey", "navy", "brown"}

ADJACENT_CATEGORIES: dict[str, list[str]] = {
    "Coats": ["Jackets", "Suit jackets and blazers"],
    "Jackets": ["Coats", "Suit jackets and blazers"],
    "Suit jackets and blazers": ["Jackets", "Coats"],
    "Tops and blouses": ["Shirts", "T-shirts", "Knitwear", "Polo shirts"],
    "Shirts": ["Tops and blouses", "Polo shirts", "T-shirts"],
    "T-shirts": ["Polo shirts", "Tops and blouses", "Shirts"],
    "Polo shirts": ["T-shirts", "Shirts", "Knitwear"],
    "Knitwear": ["Sweatshirts and hoodies", "Polo shirts", "Tops and blouses"],
    "Sweatshirts and hoodies": ["Knitwear", "T-shirts"],
    "Waistcoats": ["Knitwear"],
    "Trousers": ["Suit trousers", "Jeans", "Skirts"],
    "Suit trousers": ["Trousers"],
    "Jeans": ["Trousers"],
    "Skirts": ["Trousers", "Shorts"],
    "Shorts": ["Skirts", "Trousers"],
    "Dresses": ["Jumpsuits"],
    "Jumpsuits": ["Dresses"],
    "Heels": ["Boots", "Formal shoes", "Sandals"],
    "Boots": ["Heels", "Formal shoes"],
    "Formal shoes": ["Boots", "Heels"],
    "Trainers": ["Formal shoes", "Boots"],
    "Sandals": ["Heels", "Trainers"],
}

ADJACENT_COLOURS: dict[str, set[str]] = {
    "beige": {"cream", "brown", "white", "gold"},
    "cream": {"white", "beige"},
    "white": {"cream", "grey", "silver"},
    "brown": {"beige", "orange", "burgundy"},
    "burgundy": {"purple", "red", "pink", "brown"},
    "purple": {"burgundy", "pink"},
    "red": {"burgundy", "orange", "pink"},
    "pink": {"red", "purple", "burgundy"},
    "navy": {"blue", "black", "grey"},
    "blue": {"navy", "teal"},
    "black": {"grey", "navy"},
    "grey": {"black", "silver", "white"},
    "olive": {"green", "brown", "beige"},
    "green": {"olive", "teal"},
    "teal": {"blue", "green"},
    "gold": {"yellow", "beige"},
    "silver": {"grey", "white"},
    "yellow": {"gold", "orange"},
    "orange": {"brown", "red", "yellow"},
}


@dataclass
class Candidate:
    garment: Garment
    level: str
    score: float

    def brief(self) -> dict[str, Any]:
        return {**self.garment.brief(), "match": self.level}


@dataclass
class SlotResult:
    slot: str
    wanted: str
    priority: str
    level: str  # best level found, or "gap"
    candidates: list[Candidate] = field(default_factory=list)
    blocked: list[dict[str, str]] = field(default_factory=list)

    @property
    def best(self) -> Candidate | None:
        return self.candidates[0] if self.candidates else None


def _level(g: Garment, categories: list[str], colours: list[str]) -> str:
    fam = set(g.families)
    cat_ok = bool(categories) and g.category == categories[0]
    near_cat = g.category in categories[1:] or any(
        g.category in ADJACENT_CATEGORIES.get(c, []) for c in categories[:1]
    )
    colour_ok = bool(fam & set(colours))
    near_colour = bool(fam & set().union(*(ADJACENT_COLOURS.get(c, set()) for c in colours)))
    if cat_ok and colour_ok:
        return "exact"
    if colour_ok and near_cat:
        return "adjacent_garment"
    if (cat_ok or near_cat) and near_colour:
        return "adjacent_colour"
    return "rebalanced"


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


def retrieve(
    brief: dict[str, Any],
    owned: list[Garment],
    rules: StyleRules,
    *,
    excluded: set[str] | None = None,
    allow_unavailable: set[str] | None = None,
    avoid: set[str] | None = None,
    season: str | None = None,
    liked_colours: dict[str, float] | None = None,
    similarity: Callable[[str, list[str]], dict[str, float]] | None = None,
) -> list[SlotResult]:
    excluded = excluded or set()
    allow = allow_unavailable or set()
    avoid = avoid or set()
    liked = liked_colours or {}
    palette = set(brief.get("palette") or [])
    target_formality = brief.get("formality") or 3
    results: list[SlotResult] = []

    for target in brief.get("slots") or []:
        slot = target["slot"]
        cats = list(target.get("categories") or [])
        colours = list(target.get("colours") or [])
        res = SlotResult(slot, target.get("garment") or slot, target.get("priority", "nice"), "gap")
        pool = [g for g in owned if g.role == slot]
        sims = similarity(_query(target), [str(g.id) for g in pool]) if similarity and pool else {}
        scored: list[Candidate] = []
        for g in pool:
            level = _level(g, cats, colours)
            why, detail = blocked(g, rules, excluded, allow)
            if why:
                if why != "retired" and level in ("exact", "adjacent_garment"):
                    res.blocked.append(
                        {
                            "item_id": str(g.id),
                            "title": g.title,
                            "reason": why,
                            "detail": detail or "",
                        }
                    )
                continue
            if level == "rebalanced" and not (set(g.families) & (palette | NEUTRALS)):
                level_rank = len(LEVELS)  # off-palette: last resort
            else:
                level_rank = LEVELS.index(level)
            score = 2.0 * sims.get(str(g.id), 0.0)
            if g.formality is not None:
                score += 1 - abs(g.formality - target_formality) / 4
            if season and g.seasons and season in g.seasons:
                score += 0.3
            score += 0.3 * sum(liked.get(f, 0.0) for f in g.families)
            if rules.cover_arms and g.bare_arms is None and slot in ("top", "one_piece"):
                score -= 0.5  # sleeves unknown: prefer ones known to cover
            scored.append(Candidate(g, level, score - 10 * level_rank))
        # Another look: anything not in the last look comes first, at any level.
        scored.sort(key=lambda c: (str(c.garment.id) in avoid, -c.score))
        res.candidates = scored[:PER_SLOT]
        res.level = res.candidates[0].level if res.candidates else "gap"
        results.append(res)
    return results


def _query(target: dict[str, Any]) -> str:
    return " ".join(
        [
            target.get("garment") or "",
            *(target.get("colours") or []),
            *(target.get("categories") or []),
        ]
    )


def merged(results: list[SlotResult]) -> dict[str, list[Candidate]]:
    """Candidates per slot for the style step (several targets can share a
    slot: a base top and a layer, a belt and earrings)."""
    out: dict[str, list[Candidate]] = {}
    for r in results:
        bucket = out.setdefault(r.slot, [])
        for c in r.candidates:
            if all(c.garment.id != x.garment.id for x in bucket):
                bucket.append(c)
    return {k: v[: PER_SLOT + 2] for k, v in out.items() if v}


def feasible(results: list[SlotResult]) -> tuple[bool, list[str]]:
    """Can a full outfit be made? Returns (ok, missing essentials in words)."""
    by_slot = merged(results)
    has = lambda s: bool(by_slot.get(s))  # noqa: E731
    if has("one_piece") or (has("top") and has("bottom")):
        return True, []
    missing = []
    if not has("top"):
        missing.append("a top")
    if not has("bottom"):
        missing.append("something for your legs (trousers, jeans or a skirt)")
    return False, missing
