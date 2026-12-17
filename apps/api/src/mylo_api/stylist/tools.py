"""The stylist agent's tools. Every tool runs for the signed-in user only:
the agent can see and use this user's garments and nothing else.

Each call shows a status line in the chat ("Looking through your
jackets…"), so the user sees Mylo working while he thinks. Bad calls return
an error the agent can read and correct; they never raise.
"""

from __future__ import annotations

import json
import logging
import re
import uuid
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from mylo_api.intelligence.embeddings import EmbeddingError, TextEmbedder
from mylo_api.models.context import Context
from mylo_api.stylist import outfits, rules
from mylo_api.stylist.garments import ROLE_BY_CATEGORY, SLOTS, Garment
from mylo_api.stylist.lookups import Forecast, LookupError_, Place, Places, WeatherService
from mylo_api.stylist.lookups import forecast_line as describe_forecast
from mylo_api.stylist.schemas import FAMILY_NAMES
from mylo_api.stylist.validate import Validation, Weather, allowed, blocked, validate

log = logging.getLogger(__name__)

SEASONS = ("spring", "summer", "autumn", "winter")
SEARCH_LIMIT = 15
SLOT_WORDS = {
    "top": "tops",
    "bottom": "trousers and skirts",
    "one_piece": "dresses",
    "outer": "coats and jackets",
    "shoes": "shoes",
    "bag": "bags",
    "accessory": "accessories",
}
_WORD = re.compile(r"[a-z0-9]+")


def _words(text: str) -> set[str]:
    return set(_WORD.findall(text.lower()))


def _season(when: datetime) -> str:
    return {12: "winter", 1: "winter", 2: "winter", 3: "spring", 4: "spring", 5: "spring",
            6: "summer", 7: "summer", 8: "summer"}.get(when.month, "autumn")  # fmt: skip


def as_outfit(ids: list[str], owned: dict[str, Garment]) -> list[dict[str, str]]:
    """Garment ids -> validator entries, the slot taken from each garment's
    category. Unknown ids keep a placeholder slot; the validator rejects them."""
    out = []
    for raw in ids:
        key = str(raw).strip()
        g = owned.get(key)
        out.append({"slot": (g.role if g and g.role else "accessory"), "item_id": key})
    return out


@dataclass
class ToolBox:
    db: Session
    user_id: uuid.UUID
    owned: list[Garment]
    style_rules: rules.StyleRules
    state: dict[str, Any]  # the chat's state; tools read and update it
    now: datetime  # aware, in the stylist's time zone
    status: Callable[[str, str | None], None]
    places: Places | None = None
    weather_service: WeatherService | None = None
    embedder: TextEmbedder | None = None
    lookups_enabled: bool = True
    calls: list[str] = field(default_factory=list)
    checked: dict[frozenset[str], bool] = field(default_factory=dict)
    rule_offer: dict[str, Any] | None = None
    _places: dict[str, Place | None] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.by_id = {str(g.id): g for g in self.owned}

    # --- shared state ---------------------------------------------------------

    @property
    def excluded(self) -> set[str]:
        return set(self.state.get("excluded") or [])

    def usable(self, g: Garment) -> str | None:
        """Why this garment can't be worn now (unavailable, ruled out), or None."""
        return allowed(g, self.style_rules, self.excluded, set())

    def blocked(self, g: Garment) -> tuple[str | None, str | None]:
        """Like `usable`, but also the user's hard rules (heels, arms, colours),
        with the reason in words: ("rule", "over your 5 cm heel limit")."""
        return blocked(g, self.style_rules, self.excluded, set())

    def weather(self) -> Weather | None:
        f = (self.state.get("facts") or {}).get("forecast")
        if not f:
            return None
        return Weather(f.get("feels_like_c"), f.get("precip_probability"), f.get("precip_mm"))

    def validate(self, ids: list[str]) -> Validation:
        return validate(
            as_outfit(ids, self.by_id), self.by_id, self.style_rules, self.weather(), self.excluded
        )

    def _describe(self, g: Garment) -> dict[str, Any]:
        out = g.brief()
        out["slot"] = g.role
        if g.seasons:
            out["seasons"] = sorted(g.seasons)
        if g.occasions:
            out["occasions"] = g.occasions
        return out

    # --- tools ----------------------------------------------------------------

    def get_style_profile(self) -> dict[str, Any]:
        self.status("researching", "Reading your style rules…")
        learned = rules.inferred(self.db, self.user_id)
        likes = [k.removeprefix("colour:") for k, v in learned.items() if v["value"] == "likes"]
        dislikes = [
            k.removeprefix("colour:") for k, v in learned.items() if v["value"] == "dislikes"
        ]
        ruled_out = [self.by_id[i].title for i in self.excluded if i in self.by_id]
        return {
            "hard_rules": self.style_rules.hard_limits_text() or ["None set."],
            "style_notes": self.style_rules.style_notes,
            "learned": {"colours_they_like": likes, "colours_they_avoid_lately": dislikes},
            "ruled_out_in_this_chat": ruled_out,
        }

    def wardrobe_overview(self) -> dict[str, Any]:
        self.status("searching", "Taking stock of your wardrobe…")
        by_slot: dict[str, dict[str, Counter]] = defaultdict(
            lambda: {"categories": Counter(), "colours": Counter()}
        )
        blocked: Counter = Counter()
        n = 0
        for g in self.owned:
            why = self.usable(g)
            if why:
                if why != "retired":
                    blocked[why] += 1
                continue
            if not g.role:
                continue
            n += 1
            by_slot[g.role]["categories"][g.category] += 1
            for f in g.families[:1]:
                by_slot[g.role]["colours"][f] += 1
        return {
            "wearable_now": n,
            "by_slot": {
                slot: {
                    "count": sum(v["categories"].values()),
                    "categories": dict(v["categories"].most_common()),
                    "main_colours": dict(v["colours"].most_common()),
                }
                for slot, v in sorted(by_slot.items(), key=lambda kv: SLOTS.index(kv[0]))
            },
            "not_wearable_now": dict(blocked),  # unavailable (laundry, stored) or ruled out
        }

    def search_wardrobe(
        self,
        query: str | None = None,
        slot: str | None = None,
        categories: list[str] | None = None,
        colours: list[str] | None = None,
        min_formality: int | None = None,
        max_formality: int | None = None,
        season: str | None = None,
        exclude_ids: list[str] | None = None,
        limit: int | None = None,
    ) -> dict[str, Any]:
        what = SLOT_WORDS.get(slot or "") or (query or "your rails")
        self.status("searching", f"Looking through your {what}…")
        if slot and slot not in SLOTS:
            return {"error": f"slot must be one of {', '.join(SLOTS)}."}
        cats = {c for c in categories or [] if c in ROLE_BY_CATEGORY}
        fams = {c for c in colours or [] if c in FAMILY_NAMES}
        skip = {str(i) for i in exclude_ids or []}
        limit = max(1, min(limit or 8, SEARCH_LIMIT))

        def fits(g: Garment) -> bool:
            if not g.role or str(g.id) in skip:
                return False
            if slot and g.role != slot:
                return False
            if cats and g.category not in cats:
                return False
            if fams and not (set(g.families) & fams):
                return False
            if g.formality is not None:
                if min_formality is not None and g.formality < min_formality:
                    return False
                if max_formality is not None and g.formality > max_formality:
                    return False
            return not (season in SEASONS and g.seasons and season not in g.seasons)

        usable, not_now = [], []
        for g in (g for g in self.owned if fits(g)):
            why, detail = self.blocked(g)
            if why is None:
                usable.append(g)
            elif why != "retired":
                not_now.append({"title": g.title, "is": detail or why})
        ranked = self._rank(usable, query)
        out: dict[str, Any] = {
            "total": len(usable),
            "garments": [self._describe(g) for g in ranked[:limit]],
        }
        if not_now:
            out["matching_but_not_usable"] = not_now[:5]
        if not usable:
            out["hint"] = "Nothing wearable matches all of that. Try fewer filters or other words."
        return out

    def _rank(self, pool: list[Garment], query: str | None) -> list[Garment]:
        if not query or not pool:
            return pool
        sims = self._similarities(query, pool)
        q = _words(query)

        def score(g: Garment) -> float:
            text = f"{g.title} {g.category} {g.colour_name or ''} {' '.join(g.families)} " + (
                f"{g.summary or ''} {' '.join(g.occasions)}"
            )
            overlap = len(q & _words(text)) / max(len(q), 1)
            return sims.get(str(g.id), 0.0) * 2 + overlap

        return sorted(pool, key=score, reverse=True)

    def _similarities(self, query: str, pool: list[Garment]) -> dict[str, float]:
        if self.embedder is None:
            return {}
        from mylo_api.search.service import _vector_similarities

        try:
            vec = self.embedder.embed_texts([query])[0]
        except EmbeddingError as exc:
            log.warning("stylist search embedding failed", extra={"error": str(exc)})
            return {}
        found = _vector_similarities(
            self.db,
            self.user_id,
            vec,
            "TEXT",
            self.embedder.info.model_name,
            [g.id for g in pool],
        )
        return {str(k): v for k, v in found.items()}

    def get_garments(self, ids: list[str]) -> dict[str, Any]:
        self.status("searching", "Taking a closer look…")
        out, unknown = [], []
        for raw in ids[:12]:
            g = self.by_id.get(str(raw).strip())
            if g is None:
                unknown.append(raw)
                continue
            d = self._describe(g)
            why, detail = self.blocked(g)
            d["usable"] = why is None
            if why:
                d["not_usable_because"] = detail or why
            if g.role in ("top", "one_piece"):
                d["arms"] = {True: "bare", False: "covered", None: "unknown"}[g.bare_arms]
            out.append(d)
        result: dict[str, Any] = {"garments": out}
        if unknown:
            result["not_in_wardrobe"] = unknown
        return result

    def _place(self, name: str, city: str | None) -> Place | None:
        key = f"{name}|{city or ''}".lower()
        if key in self._places:
            return self._places[key]
        place = None
        if self.places is not None and self.lookups_enabled:
            place = self.places.find(name, city if city and city.lower() != name.lower() else None)
            if place is None and city and city.lower() != name.lower():
                place = self.places.find(city, None)  # the venue isn't mapped: use the city
        self._places[key] = place
        return place

    def find_place(self, name: str, city: str | None = None) -> dict[str, Any]:
        self.status("researching", f"Looking up {name}…")
        try:
            place = self._place(name, city)
        except LookupError_ as exc:
            log.warning("place lookup failed", extra={"error": str(exc)})
            return {"found": False, "note": "The map lookup isn't available right now."}
        if place is None:
            return {"found": False, "note": f"Couldn't find {name} on the map."}
        facts = dict(self.state.get("facts") or {})
        facts["place"] = place.as_dict()
        self.state["facts"] = facts
        return {
            "found": True,
            **{k: v for k, v in place.as_dict().items() if k not in ("lat", "lon")},
        }

    def get_weather(
        self, place: str, when: str | None = None, city: str | None = None
    ) -> dict[str, Any]:
        label = city or place
        self.status("researching", f"Checking the {label} weather…")
        if not self.lookups_enabled or self.weather_service is None:
            return {"found": False, "note": "The weather service isn't available right now."}
        at, time_known = self._when(when)
        try:
            p = self._place(place, city)
            if p is None:
                return {
                    "found": False,
                    "note": f"Couldn't find {place} on the map, so no forecast.",
                }
            f: Forecast | None = self.weather_service.forecast(p.lat, p.lon, at)
        except LookupError_ as exc:
            log.warning("weather lookup failed", extra={"error": str(exc)})
            return {"found": False, "note": "The weather service isn't available right now."}
        if f is None:
            return {"found": False, "note": "No forecast yet for that date (too far ahead)."}
        line = describe_forecast(f)
        facts = dict(self.state.get("facts") or {})
        facts.update(
            place=p.as_dict(),
            forecast=f.as_dict(),
            forecast_line=line,
            when=at.isoformat(),
        )
        self.state["facts"] = facts
        ctx = Context(
            user_id=self.user_id,
            occasion=None,
            location=p.as_dict(),
            event_time=at,
            weather_snapshot=f.as_dict(),
            weather_source=f.source,
        )
        self.db.add(ctx)
        self.db.flush()
        self.state["context_id"] = str(ctx.id)
        out = {"found": True, "place": p.name, "forecast": line, "for": f.at, **f.as_dict()}
        out.pop("fetched_at", None)
        if not time_known:
            out["note"] = "No time given: this is the midday forecast."
        out["season"] = _season(at)
        return out

    def _when(self, raw: str | None) -> tuple[datetime, bool]:
        tz = self.now.tzinfo or ZoneInfo("Europe/London")
        if raw:
            try:
                dt = datetime.fromisoformat(raw.strip())
                has_time = "T" in raw or " " in raw.strip()
                if not has_time:
                    dt = dt.replace(hour=12)
                return (dt if dt.tzinfo else dt.replace(tzinfo=tz)), has_time
            except ValueError:
                pass
        return self.now, bool(raw is None)

    def get_saved_outfits(self) -> dict[str, Any]:
        self.status("searching", "Checking your saved looks…")
        out = []
        for o in outfits.saved(self.db, self.user_id)[:15]:
            v = outfits.view(self.db, o)
            if v["missing"]:
                continue
            out.append(
                {
                    "id": v["id"],
                    "name": v["name"],
                    "occasion": v["occasion"],
                    "items": [{"id": s["item_id"], "title": s["title"]} for s in v["slots"]],
                }
            )
        return {"saved_outfits": out}

    def check_outfit(self, item_ids: list[str]) -> dict[str, Any]:
        n = len(self.checked) + 1
        self.status("tailoring", f"Checking look {n} against your rules…" if n <= 3 else None)
        ids = [str(i).strip() for i in item_ids]
        v = self.validate(ids)
        self.checked[frozenset(ids)] = v.ok
        return {
            "ok": v.ok,
            "problems": [e.message for e in v.errors],
            "notes": [w.message for w in v.warnings],
            "pieces": [
                {"id": i, "title": self.by_id[i].title, "slot": self.by_id[i].role}
                for i in ids
                if i in self.by_id
            ],
        }

    def remember_for_this_chat(
        self,
        exclude_item_ids: list[str] | None = None,
        max_heel_cm: float | None = None,
        cover_arms: bool | None = None,
        avoid_colours: list[str] | None = None,
    ) -> dict[str, Any]:
        """Applies straight away for this chat. Saving a rule for good is the
        user's call: the chat offers a button."""
        self.status("researching", "Noted…")
        ex = self.excluded | {i for i in exclude_item_ids or [] if i in self.by_id}
        self.state["excluded"] = sorted(ex)
        offer: dict[str, Any] = {}
        if max_heel_cm is not None and 0 < max_heel_cm <= 30:
            self.style_rules.max_heel_cm = float(max_heel_cm)
            offer["max_heel_cm"] = float(max_heel_cm)
        if cover_arms:
            self.style_rules.cover_arms = True
            offer["cover_arms"] = True
        fams = [c for c in avoid_colours or [] if c in FAMILY_NAMES]
        if fams:
            self.style_rules.avoid_colours = sorted(set(self.style_rules.avoid_colours) | set(fams))
            offer["avoid_colours"] = fams
        if offer:
            sr = dict(self.state.get("session_rules") or {})
            sr.update(offer)
            self.state["session_rules"] = sr
            self.rule_offer = {**(self.rule_offer or {}), **offer}
        return {
            "hard_rules_now": self.style_rules.hard_limits_text(),
            "ruled_out_in_this_chat": [self.by_id[i].title for i in sorted(ex)],
        }

    # --- dispatch -------------------------------------------------------------

    def run(self, name: str, arguments: str) -> str:
        self.calls.append(name)
        try:
            args = json.loads(arguments or "{}")
            if not isinstance(args, dict):
                raise ValueError
        except ValueError:
            return json.dumps({"error": "Arguments must be a JSON object."})
        fn = TOOLS.get(name)
        if fn is None:
            return json.dumps({"error": f"No tool called {name}."})
        try:
            result = fn(self, **{k: v for k, v in args.items() if v is not None})
        except TypeError as exc:
            return json.dumps({"error": f"Bad arguments: {exc}"})
        return json.dumps(result, ensure_ascii=False, default=str)


TOOLS: dict[str, Callable[..., dict[str, Any]]] = {
    "get_style_profile": ToolBox.get_style_profile,
    "wardrobe_overview": ToolBox.wardrobe_overview,
    "search_wardrobe": ToolBox.search_wardrobe,
    "get_garments": ToolBox.get_garments,
    "find_place": ToolBox.find_place,
    "get_weather": ToolBox.get_weather,
    "get_saved_outfits": ToolBox.get_saved_outfits,
    "check_outfit": ToolBox.check_outfit,
    "remember_for_this_chat": ToolBox.remember_for_this_chat,
}


def _fn(name: str, description: str, props: dict[str, Any]) -> dict[str, Any]:
    """A strict function tool: every field required, null meaning 'any'."""
    return {
        "type": "function",
        "name": name,
        "description": description,
        "strict": True,
        "parameters": {
            "type": "object",
            "additionalProperties": False,
            "required": list(props),
            "properties": props,
        },
    }


def _nullable(schema: dict[str, Any]) -> dict[str, Any]:
    t = schema["type"]
    out = {**schema, "type": [t, "null"]}
    if "enum" in schema:
        out["enum"] = [*schema["enum"], None]
    return out


def definitions() -> list[dict[str, Any]]:
    cats = sorted(ROLE_BY_CATEGORY)
    ids = {"type": "array", "items": {"type": "string"}}
    return [
        _fn(
            "get_style_profile",
            "The user's hard style rules (absolute), notes and learned colour preferences.",
            {},
        ),
        _fn(
            "wardrobe_overview",
            "What the user can wear now: counts per slot by category and main colour.",
            {},
        ),
        _fn(
            "search_wardrobe",
            "Search the user's wearable garments. Filters combine; null means any. "
            "`query` ranks by meaning (style, fabric, occasion, colour words). "
            "Returns up to `limit` garments with ids, best first.",
            {
                "query": _nullable({"type": "string"}),
                "slot": _nullable({"type": "string", "enum": list(SLOTS)}),
                "categories": _nullable(
                    {"type": "array", "items": {"type": "string", "enum": cats}}
                ),
                "colours": _nullable(
                    {"type": "array", "items": {"type": "string", "enum": list(FAMILY_NAMES)}}
                ),
                "min_formality": _nullable(
                    {"type": "integer", "description": "1 casual to 5 black tie"}
                ),
                "max_formality": _nullable({"type": "integer"}),
                "season": _nullable({"type": "string", "enum": list(SEASONS)}),
                "exclude_ids": _nullable(ids),
                "limit": _nullable({"type": "integer", "description": "1-15, default 8"}),
            },
        ),
        _fn(
            "get_garments",
            "Full details for garments by id: sleeves, seasons, formality, heel, availability.",
            {"ids": ids},
        ),
        _fn(
            "find_place",
            "Look up a venue or area on the map: what kind of place it is and where.",
            {"name": {"type": "string"}, "city": _nullable({"type": "string"})},
        ),
        _fn(
            "get_weather",
            "The forecast for a place at a local time (ISO 'YYYY-MM-DDTHH:MM', or a date "
            "'YYYY-MM-DD' for midday, or null for now). Finds the place itself. Its result "
            "is used by check_outfit.",
            {
                "place": {"type": "string"},
                "when": _nullable({"type": "string"}),
                "city": _nullable({"type": "string"}),
            },
        ),
        _fn("get_saved_outfits", "The user's saved outfits, with their garments.", {}),
        _fn(
            "check_outfit",
            "Check a look against the user's rules, the weather and what makes a complete "
            "outfit. Every look you answer with must pass.",
            {"item_ids": ids},
        ),
        _fn(
            "remember_for_this_chat",
            "Apply what the user just said for the rest of this chat: garments ruled out, "
            "or a lasting rule (heel limit, arms covered, colours to avoid). null = no change.",
            {
                "exclude_item_ids": _nullable(ids),
                "max_heel_cm": _nullable({"type": "number"}),
                "cover_arms": _nullable({"type": "boolean"}),
                "avoid_colours": _nullable(
                    {"type": "array", "items": {"type": "string", "enum": list(FAMILY_NAMES)}}
                ),
            },
        ),
    ]
