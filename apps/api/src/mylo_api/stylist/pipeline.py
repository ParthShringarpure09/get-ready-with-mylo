"""One styling turn: understand -> plan -> retrieve -> style + validate ->
show. Runs as a STYLING_TURN job in the worker; every step emits progress
events the browser streams (and the mascot follows).

The same five steps serve "uni tomorrow" and a wedding; only the depth
changes. Nothing reaches the user unless it passed the deterministic
validator, and every garment in an outfit is an id from this user's
wardrobe.
"""

from __future__ import annotations

import logging
import re
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from mylo_api.config import get_settings
from mylo_api.intelligence.embeddings import EmbeddingError, TextEmbedder
from mylo_api.jobs import queue
from mylo_api.models.context import Context
from mylo_api.models.job import ProcessingJob
from mylo_api.models.outfit import Outfit
from mylo_api.models.styling import StylingBrief, StylingEvent, StylingMessage, StylingSession
from mylo_api.stylist import garments as wardrobe_facts
from mylo_api.stylist import learn, outfits, retrieve, rules
from mylo_api.stylist.lookups import (
    Forecast,
    LookupError_,
    Place,
    Places,
    WeatherService,
    forecast_line,
)
from mylo_api.stylist.model import StylistModel, StylistModelError
from mylo_api.stylist.prompts import PROMPT_VERSION
from mylo_api.stylist.schemas import Brief, Understanding, style_schema
from mylo_api.stylist.validate import Validation, Weather, validate

log = logging.getLogger(__name__)
HISTORY = 12


@dataclass
class StylistProviders:
    model: StylistModel
    places: Places | None = None
    weather: WeatherService | None = None
    text_embedder: TextEmbedder | None = None


# --- progress events ---------------------------------------------------------


class Emitter:
    """Writes a turn's events in their own short transactions, so the browser
    sees them while the turn is still running. Text deltas are batched."""

    def __init__(self, engine: Engine, job: ProcessingJob) -> None:
        self.engine = engine
        self.job_id, self.user_id = job.id, job.user_id
        self._buf = ""
        self._last = time.monotonic()

    def _write(self, type_: str, data: dict[str, Any] | None) -> None:
        with Session(self.engine) as s:
            s.add(
                StylingEvent(
                    job_id=self.job_id,
                    user_id=self.user_id,
                    type=type_,
                    data=data,
                    created_at=datetime.now(UTC),
                )
            )
            s.commit()

    def flush(self) -> None:
        if self._buf:
            self._write("delta", {"text": self._buf})
            self._buf = ""
        self._last = time.monotonic()

    def status(self, state: str, line: str | None = None) -> None:
        self.flush()
        self._write("status", {"state": state, "line": line})

    def delta(self, text: str) -> None:
        self._buf += text
        if len(self._buf) >= 60 or time.monotonic() - self._last > 0.15:
            self.flush()

    def message(self, msg: StylingMessage) -> None:
        self.flush()
        self._write("message", message_out(msg))

    def done(self) -> None:
        self.flush()
        self._write("done", None)


def message_out(m: StylingMessage) -> dict[str, Any]:
    return {
        "id": str(m.id),
        "role": m.role,
        "content": m.content,
        "payload": m.payload,
        "created_at": m.created_at.isoformat(),
    }


# --- helpers -----------------------------------------------------------------


def _history(db: Session, session: StylingSession) -> list[dict[str, str]]:
    rows = db.scalars(
        select(StylingMessage)
        .where(StylingMessage.session_id == session.id)
        .order_by(StylingMessage.created_at.desc())
        .limit(HISTORY)
    )
    return [{"role": m.role, "content": m.content[:1200]} for m in reversed(list(rows))]


def _season(when: datetime) -> str:
    m = when.month
    return {12: "winter", 1: "winter", 2: "winter", 3: "spring", 4: "spring", 5: "spring",
            6: "summer", 7: "summer", 8: "summer"}.get(m, "autumn")  # fmt: skip


def _match_exclusions(words: list[str], owned: list[wardrobe_facts.Garment]) -> set[str]:
    """Map "the blazer", "my black jeans" to garment ids (title word overlap)."""
    out: set[str] = set()
    for phrase in words:
        tokens = {
            t
            for t in re.findall(r"[a-z]+", phrase.lower())
            if t not in {"the", "my", "no", "not", "a"}
        }
        if not tokens:
            continue
        for g in owned:
            title = set(re.findall(r"[a-z]+", f"{g.title} {g.category}".lower()))
            if tokens <= title or (len(tokens) == 1 and tokens & title):
                out.add(str(g.id))
    return out


def _generic(slot: str, garment: str, palette: list[str], priority: str) -> dict[str, Any]:
    return {
        "slot": slot,
        "garment": garment,
        "categories": [],
        "colours": palette,
        "priority": priority,
        "styling": None,
    }


def ensure_structure(brief: dict[str, Any]) -> dict[str, Any]:
    """A brief always gives the wardrobe a way to make a full outfit."""
    slots = {s["slot"] for s in brief.get("slots") or []}
    palette = brief.get("palette") or []
    extra = []
    if brief.get("structure") != "one_piece" or "one_piece" not in slots:
        if "top" not in slots:
            extra.append(_generic("top", "top", palette, "must"))
        if "bottom" not in slots:
            extra.append(_generic("bottom", "trousers or skirt", palette, "must"))
    if "shoes" not in slots:
        extra.append(_generic("shoes", "shoes", palette, "nice"))
    return {**brief, "slots": [*(brief.get("slots") or []), *extra]}


GAP_LINE = "No {wanted}? I've got a plan…"


# --- the turn ----------------------------------------------------------------


class Turn:
    def __init__(
        self,
        db: Session,
        session: StylingSession,
        providers: StylistProviders,
        emit: Emitter,
    ) -> None:
        self.db, self.session, self.p, self.emit = db, session, providers, emit
        self.user_id = session.user_id
        self.state: dict[str, Any] = dict(session.state or {})
        self.settings = get_settings()
        self.rules = rules.load(db, self.user_id)
        self.owned = wardrobe_facts.wardrobe(db, self.user_id)

    # entry points ----------------------------------------------------------

    def run(self, payload: dict[str, Any]) -> None:
        action = payload.get("action")
        if action:
            self.on_action(action)
        else:
            self.on_message(payload["text"])
        self.session.state = self.state
        self.session.updated_at = datetime.now(UTC)

    def on_action(self, action: dict[str, Any]) -> None:
        kind = action.get("type")
        if kind == "accept":
            self.build()
        elif kind in ("another_look", "reject"):
            self.another(reject=kind == "reject")
        else:
            raise ValueError(f"unknown action {kind!r}")

    def on_message(self, text: str) -> None:
        self.emit.status("researching", None)
        u = self.understand(text)
        if u.exclusions:
            ex = set(self.state.get("excluded") or []) | _match_exclusions(u.exclusions, self.owned)
            self.state["excluded"] = sorted(ex)
        if u.stated_rules:
            self.offer_rule(u)
            if u.intent == "rule":
                return
        if u.intent == "accept" and self.state.get("brief_id"):
            self.build()
        elif u.intent in ("reject", "another_look") and self.state.get("brief_id"):
            self.another(reject=u.intent == "reject", feedback=u.change_request or text)
        elif u.intent == "change" and self.state.get("brief_id"):
            self.request_update(u)
            built = bool(self.state.get("outfit_id"))
            self.plan(feedback=u.change_request or text)
            if built:
                self.build()
            else:
                self.pitch()
        elif u.intent in ("new_request", "answer", "change", "accept", "reject", "another_look"):
            new = u.intent == "new_request" and bool(self.state.get("request"))
            if new:  # a different occasion: fresh request, fresh question allowance
                self.state = {k: v for k, v in self.state.items() if k in ("excluded",)}
                self.state["excluded"] = sorted(_match_exclusions(u.exclusions, self.owned))
            self.request_update(u)
            if not self.state.get("request", {}).get("occasion"):
                self.say("chat", {"note": "no occasion yet", "message": text})
                return
            self.lookups()
            q = u.question
            if q and not self.state.get("asked"):
                self.state["asked"] = True
                self.state["question"] = q.about
                self.say("question", {"question": q.text}, quick=[])
                return
            self.plan()
            self.pitch()
        else:
            self.say("chat", {"message": text})

    # steps -----------------------------------------------------------------

    def understand(self, text: str) -> Understanding:
        tz = ZoneInfo(self.settings.stylist_timezone)
        payload = {
            "now": datetime.now(tz).strftime("%A %d %B %Y, %H:%M"),
            "conversation": _history(self.db, self.session),
            "request_so_far": self.state.get("request") or {},
            "already_asked": bool(self.state.get("asked")),
            "brief_pitched": bool(self.state.get("brief_id")),
            "outfit_shown": bool(self.state.get("outfit_id")),
            "message": text,
        }
        return self.p.model.understand(payload)

    def request_update(self, u: Understanding) -> None:
        req = dict(self.state.get("request") or {})
        for key in ("occasion", "label", "venue", "area", "city", "when_local", "date_local"):
            val = getattr(u, key)
            if val:
                req[key] = val
        if u.time_known:
            req["time_known"] = True
        if u.dress_code != "unknown":
            req["dress_code"] = u.dress_code
        req["tone"] = u.tone
        cues = list(dict.fromkeys([*(req.get("vibe_cues") or []), *u.vibe_cues]))
        req["vibe_cues"] = cues[:8]
        self.state["request"] = req

    def lookups(self) -> None:
        """Venue and weather, from real services. Recorded with their source."""
        req = self.state.get("request") or {}
        key = "|".join(
            str(req.get(k) or "") for k in ("venue", "area", "city", "when_local", "date_local")
        )
        if self.state.get("facts_key") == key:
            return  # nothing changed since the last lookup
        facts: dict[str, Any] = {"place": None, "forecast": None, "notes": []}
        place_name = req.get("venue") or req.get("area") or req.get("city")
        city = req.get("city")
        if self.settings.stylist_lookups_enabled and place_name and self.p.places:
            label = city or place_name
            self.emit.status(
                "researching",
                f"Looking up {req.get('venue')}…" if req.get("venue") else f"Checking {label}…",
            )
            place: Place | None = None
            try:
                place = self.p.places.find(place_name, city if place_name != city else None)
                if place is None and req.get("venue") and (req.get("area") or city):
                    facts["notes"].append(f"Couldn't find {req['venue']} on the map.")
                    place = self.p.places.find(req.get("area") or city, None)
            except LookupError_ as exc:
                log.warning("place lookup failed", extra={"error": str(exc)})
                facts["notes"].append("The map lookup isn't available right now.")
            if place:
                facts["place"] = place.as_dict()
                city = city or place.city
        when = self._when(req)
        if when and self.p.weather and facts["place"] and self.settings.stylist_lookups_enabled:
            self.emit.status("researching", f"Checking the {city or 'local'} weather…")
            try:
                f: Forecast | None = self.p.weather.forecast(
                    facts["place"]["lat"], facts["place"]["lon"], when
                )
                if f:
                    facts["forecast"] = f.as_dict()
                    facts["forecast_line"] = forecast_line(f)
                    if not req.get("time_known"):
                        facts["notes"].append("Time not given: forecast for midday.")
                else:
                    facts["notes"].append("No forecast yet for that date.")
            except LookupError_ as exc:
                log.warning("weather lookup failed", extra={"error": str(exc)})
                facts["notes"].append("The weather service isn't available right now.")
        elif not facts["place"]:
            facts["notes"].append("No place given, so no weather.")
        elif not when:
            facts["notes"].append("No date given, so no forecast.")
        self.state["facts"] = facts
        self.state["facts_key"] = key
        ctx = Context(
            user_id=self.user_id,
            occasion=(req.get("label") or req.get("occasion") or "")[:100] or None,
            dress_code=req.get("dress_code"),
            location=facts["place"],
            event_time=when,
            weather_snapshot=facts["forecast"],
            weather_source=(facts["forecast"] or {}).get("source"),
        )
        self.db.add(ctx)
        self.db.flush()
        self.state["context_id"] = str(ctx.id)

    def _when(self, req: dict[str, Any]) -> datetime | None:
        tz = ZoneInfo(self.settings.stylist_timezone)
        raw = req.get("when_local")
        try:
            if raw:
                return datetime.fromisoformat(raw).replace(tzinfo=tz)
            if req.get("date_local"):
                return datetime.fromisoformat(req["date_local"]).replace(hour=12, tzinfo=tz)
        except ValueError:
            return None
        return None

    def _saved_for_plan(self) -> list[dict[str, str]]:
        out = []
        for o in outfits.saved(self.db, self.user_id)[:15]:
            v = outfits.view(self.db, o)
            if not v["missing"]:
                out.append(
                    {"id": v["id"], "name": v["name"] or "", "occasion": v["occasion"] or ""}
                )
        return out

    def plan(self, feedback: str | None = None) -> Brief:
        self.emit.status("crafting", "Sketching your look…")
        saved = self._saved_for_plan()
        payload = {
            "request": self.state.get("request") or {},
            "facts": {k: v for k, v in (self.state.get("facts") or {}).items() if k != "place"}
            | {"venue_type": ((self.state.get("facts") or {}).get("place") or {}).get("kind")},
            "hard_rules": self.rules.hard_limits_text(),
            "style_notes": self.rules.style_notes,
            "learned_preferences": rules.inferred(self.db, self.user_id),
            "saved_outfits": saved,
            "feedback": feedback,
        }
        brief = self.p.model.plan(payload)
        if brief.suggest_saved_id not in {s["id"] for s in saved}:
            brief.suggest_saved_id = None
        prev = self.state.get("brief_id")
        version = 1
        if prev:
            old = self.db.get(StylingBrief, uuid.UUID(prev))
            if old is not None:
                old.status = "SUPERSEDED"
                version = old.version + 1
        row = StylingBrief(
            user_id=self.user_id,
            session_id=self.session.id,
            context_id=uuid.UUID(self.state["context_id"])
            if self.state.get("context_id")
            else None,
            version=version,
            status="PROPOSED",
            brief={
                **brief.model_dump(),
                "request": self.state.get("request"),
                "facts": self.state.get("facts"),
            },
            provenance={
                "prompt": PROMPT_VERSION,
                "model": getattr(self.p.model, "name", "unknown"),
            },
        )
        self.db.add(row)
        self.db.flush()
        self.state["brief_id"] = str(row.id)
        return brief

    def pitch(self) -> None:
        brief = self._brief()
        self.say(
            "pitch",
            {"pitch": brief["pitch"], "vibe": brief["vibe"], "extras": brief.get("extras")},
            quick=["Yes, build it", "Something different"],
        )

    def _brief(self) -> dict[str, Any]:
        row = self.db.get(StylingBrief, uuid.UUID(self.state["brief_id"]))
        return row.brief

    def _weather(self) -> Weather | None:
        f = (self.state.get("facts") or {}).get("forecast")
        if not f:
            return None
        return Weather(f.get("feels_like_c"), f.get("precip_probability"), f.get("precip_mm"))

    def _similarity(self):
        embedder = self.p.text_embedder
        if embedder is None:
            return None
        from mylo_api.search.service import _vector_similarities

        def sim(text: str, ids: list[str]) -> dict[str, float]:
            try:
                vec = embedder.embed([text])[0]
            except EmbeddingError:
                return {}
            found = _vector_similarities(
                self.db,
                self.user_id,
                vec,
                "TEXT",
                embedder.info.model_name,
                [uuid.UUID(i) for i in ids],
            )
            return {str(k): v for k, v in found.items()}

        return sim

    def build(
        self, avoid: set[str] | None = None, feedback: str | None = None, revised: bool = False
    ) -> None:
        brief_row = self.db.get(StylingBrief, uuid.UUID(self.state["brief_id"]))
        brief_row.status = "ACCEPTED"
        brief = ensure_structure(brief_row.brief)
        when = self._when(self.state.get("request") or {}) or datetime.now(UTC)
        self.emit.status("searching", "Raiding your wardrobe…")
        liked = {
            k.removeprefix("colour:"): (v["confidence"] or 0) * (1 if v["value"] == "likes" else -1)
            for k, v in rules.inferred(self.db, self.user_id).items()
            if k.startswith("colour:")
        }
        results = retrieve.retrieve(
            brief,
            self.owned,
            self.rules,
            excluded=set(self.state.get("excluded") or []),
            avoid=avoid,
            season=_season(when),
            liked_colours=liked,
            similarity=self._similarity(),
        )
        ok, missing = retrieve.feasible(results)
        if not ok:
            self.too_small(missing, results)
            return
        gaps = [r for r in results if r.priority == "must" and r.level not in ("exact",)]
        if gaps:
            self.emit.status("hmm", GAP_LINE.format(wanted=gaps[0].wanted))
        self.emit.status("tailoring", "Adding the finishing touches…")
        picks, style, validation = self.style(brief, results, feedback)
        if style is not None and style.revise_brief and not revised:
            self.plan(feedback=f"Rethink: {style.revise_brief}")
            self.build(avoid=avoid, revised=True)
            return
        if picks is None:
            self.too_small(["a combination that works together"], results)
            return
        self.show(brief, brief_row, results, picks, style, validation)

    def style(self, brief, results, feedback):
        """Model chooses; the validator decides. One retry with the problems,
        then a deterministic repair. Returns (picks, style, validation) or
        (None, None, None) if no valid outfit can be made."""
        by_slot = retrieve.merged(results)
        candidates = {slot: [str(c.garment.id) for c in cs] for slot, cs in by_slot.items()}
        owned = {str(g.id): g for g in self.owned}
        schema = style_schema(candidates)
        payload = {
            "brief": {
                k: brief.get(k)
                for k in (
                    "title",
                    "vibe",
                    "palette",
                    "formality",
                    "structure",
                    "slots",
                    "fallbacks",
                    "rules",
                    "extras",
                )
            },
            "request": self.state.get("request"),
            "weather": (self.state.get("facts") or {}).get("forecast_line"),
            "hard_rules": self.rules.hard_limits_text(),
            "candidates": {slot: [c.brief() for c in cs] for slot, cs in by_slot.items()},
            "feedback": feedback,
        }
        weather = self._weather()
        excluded = set(self.state.get("excluded") or [])
        style = None
        for attempt in range(2):
            style = self.p.model.style(payload, schema)
            outfit = picks_from(style, candidates)
            v = validate(outfit, owned, self.rules, weather, excluded)
            if v.ok:
                return outfit, style, v
            log.info(
                "outfit failed validation",
                extra={"attempt": attempt, "codes": [e.code for e in v.errors]},
            )
            payload["feedback"] = "Problems with your last choice: " + "; ".join(
                e.message for e in v.errors
            )
        repaired = repair(outfit, by_slot, owned, self.rules, weather, excluded)
        if repaired is None:
            return None, None, None
        return repaired[0], style, repaired[1]

    def show(self, brief, brief_row, results, picks, style, validation: Validation) -> None:
        owned = {str(g.id): g for g in self.owned}
        chosen = [(p["slot"], owned[p["item_id"]]) for p in picks]
        chosen_ids = {str(g.id) for _, g in chosen}
        gaps, worth = [], []
        for r in results:
            hit = next((c for c in r.candidates if str(c.garment.id) in chosen_ids), None)
            used = hit.garment if hit else None
            level = hit.level if hit else r.level
            if used is None:
                if r.level != "gap" or r.priority != "must":
                    continue  # optional, or the stylist chose to leave it out
            elif level == "exact":
                continue
            blocked = r.blocked[0] if r.blocked else None
            outcome = blocked["reason"] if blocked else "not_owned"
            gaps.append(
                {
                    "slot": r.slot,
                    "wanted": r.wanted,
                    "used_instead": str(used.id) if used else None,
                    "used_title": used.title if used else None,
                    "outcome": outcome,  # not_owned | unavailable | excluded | rule | uncertain
                    "blocked_title": blocked["title"] if blocked else None,
                    "blocked_detail": blocked.get("detail") if blocked else None,
                }
            )
            if (
                outcome == "not_owned"
                and r.priority == "must"
                and r.level in ("adjacent_colour", "rebalanced", "gap")
            ):
                worth.append(r.wanted)
        vis = style.visualisation.model_dump() if style is not None else {}
        tips = [t for t in (style.tips if style is not None else [])][:4]
        explanation = (style.explanation if style is not None else "")[:400]
        req = self.state.get("request") or {}
        outfit = outfits.create(
            self.db,
            self.user_id,
            chosen,
            {
                "occasion": req.get("label") or req.get("occasion"),
                "explanation": explanation,
                "tips": tips,
                "gaps": gaps,
                "worth_adding": worth[:3],
                "notes": [w.message for w in validation.warnings],
                "visualisation": vis,
                "brief_id": str(brief_row.id),
                "brief_title": brief.get("title"),
                "session_id": str(self.session.id),
                "weather": (self.state.get("facts") or {}).get("forecast_line"),
            },
            context_id=uuid.UUID(self.state["context_id"])
            if self.state.get("context_id")
            else None,
        )
        previous = self.state.get("outfit_id")
        self.state["outfit_id"] = str(outfit.id)
        self.state.setdefault("shown", [])
        self.state["shown"] = list(dict.fromkeys([*self.state["shown"], *chosen_ids]))[-30:]
        self.emit.status("reveal", "Here's your look ✨")
        saved_hint = None
        if brief.get("suggest_saved_id") and not previous:
            o = self.db.get(Outfit, uuid.UUID(brief["suggest_saved_id"]))
            if o and o.user_id == self.user_id:
                saved_hint = {"id": str(o.id), "name": o.name}
        facts = {
            "outfit": [{"slot": s, "title": g.title} for s, g in chosen],
            "why": explanation,
            "stand_ins": [
                {
                    "wanted": g["wanted"],
                    "used": g["used_title"],
                    "why": g["outcome"],
                    "blocked": g["blocked_title"],
                    "blocked_because": g["blocked_detail"],
                }
                for g in gaps
                if g["used_title"]
            ],
            "missing": [g["wanted"] for g in gaps if not g["used_title"]],
            "worth_adding": worth[:3],
            "weather": (self.state.get("facts") or {}).get("forecast_line"),
            "saved_outfit_that_fits": saved_hint["name"] if saved_hint else None,
            "another_look": bool(previous),
        }
        payload = {"outfit_id": str(outfit.id), "saved_hint": saved_hint, "quick": ["Another look"]}
        self.say("outfit", facts, payload=payload)

    def another(self, reject: bool, feedback: str | None = None) -> None:
        prev = self.state.get("outfit_id")
        if prev:
            outfits.record(
                self.db,
                self.user_id,
                uuid.UUID(prev),
                "DISLIKED" if reject else "ANOTHER_LOOK",
                reason=feedback,
            )
            if reject:
                learn.update(self.db, self.user_id)
            self.build(avoid=set(self.state.get("shown") or []), feedback=feedback)
        else:  # rejecting the pitch: rethink the direction
            self.plan(feedback=feedback or "The user wants a different direction.")
            self.pitch()

    def too_small(self, missing: list[str], results) -> None:
        self.emit.status("hmm", "Hmm, the rails are looking light…")
        self.say(
            "too_small",
            {"missing": missing, "wardrobe_size": len(self.owned)},
            payload={"link": {"href": "/wardrobe", "label": "Add clothes to your wardrobe"}},
        )

    def offer_rule(self, u: Understanding) -> None:
        r = u.stated_rules
        assert r is not None
        proposal = {
            "max_heel_cm": r.max_heel_cm,
            "cover_arms": r.cover_arms,
            "avoid_colours": list(r.avoid_colours),
        }
        proposal = {k: v for k, v in proposal.items() if v not in (None, [], False)}
        if not proposal:
            return
        # Applies straight away in this chat; saving it for good is the user's call.
        if "max_heel_cm" in proposal:
            self.rules.max_heel_cm = proposal["max_heel_cm"]
        if proposal.get("cover_arms"):
            self.rules.cover_arms = True
        if proposal.get("avoid_colours"):
            self.rules.avoid_colours = sorted(
                set(self.rules.avoid_colours) | set(proposal["avoid_colours"])
            )
        self.state["session_rules"] = proposal
        if u.intent == "rule":
            self.say("rule", {"rule": proposal}, payload={"rule_offer": proposal})

    def say(
        self,
        situation: str,
        facts: dict[str, Any],
        quick: list[str] | None = None,
        payload: dict[str, Any] | None = None,
    ) -> None:
        req = self.state.get("request") or {}
        full = {
            "situation": situation,
            "tone": req.get("tone", "playful"),
            "occasion": req.get("label") or req.get("occasion"),
            "first_message": not self.state.get("spoke"),
            **facts,
        }
        text = ""
        for chunk in self.p.model.reply(full):
            text += chunk
            self.emit.delta(chunk)
        text = text.strip() or "Right, let's see…"
        body = dict(payload or {})
        if quick is not None:
            body["quick"] = quick
        if situation == "question":
            body["question"] = True
        msg = StylingMessage(
            user_id=self.user_id,
            session_id=self.session.id,
            role="mylo",
            content=text[:4000],
            payload=body or None,
        )
        self.db.add(msg)
        self.db.flush()
        self.state["spoke"] = True
        self.emit.message(msg)


def picks_from(style, candidates: dict[str, list[str]]) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for slot in candidates:
        if slot in ("top", "accessory"):
            for i in getattr(style, f"{slot}_ids", []) or []:
                if i != "none":
                    out.append({"slot": slot, "item_id": i})
        else:
            i = getattr(style, f"{slot}_id", "none")
            if i != "none":
                out.append({"slot": slot, "item_id": i})
    return out


def repair(outfit, by_slot, owned, rules_, weather, excluded):
    """Deterministic fix-up after the model's retry still failed: drop items
    the validator rejected, refill required slots with the best candidate
    that passes. Returns (picks, validation) or None."""
    bad = {
        e.item_id for e in validate(outfit, owned, rules_, weather, excluded).errors if e.item_id
    }
    picks = [p for p in outfit if p["item_id"] not in bad]
    # Keep the structure valid: drop a stray bottom with a dress, extra tops.
    v = validate(picks, owned, rules_, weather, excluded)
    for slot in ("top", "bottom", "one_piece", "shoes", "outer"):
        if v.ok:
            break
        if any(p["slot"] == slot for p in picks):
            continue
        for c in by_slot.get(slot, []):
            trial = [*picks, {"slot": slot, "item_id": str(c.garment.id)}]
            tv = validate(trial, owned, rules_, weather, excluded)
            if len(tv.errors) < len(v.errors):
                picks, v = trial, tv
                break
    if not v.ok:
        # Last resort: rebuild greedily from the best valid candidates.
        picks = []
        for slot in ("top", "bottom", "shoes", "outer", "bag"):
            for c in by_slot.get(slot, []):
                trial = [*picks, {"slot": slot, "item_id": str(c.garment.id)}]
                if not any(
                    e.item_id == str(c.garment.id)
                    for e in validate(trial, owned, rules_, weather, excluded).errors
                ):
                    picks = trial
                    break
        v = validate(picks, owned, rules_, weather, excluded)
        if not v.ok and by_slot.get("one_piece"):
            for c in by_slot["one_piece"]:
                trial = [p for p in picks if p["slot"] not in ("top", "bottom")] + [
                    {"slot": "one_piece", "item_id": str(c.garment.id)}
                ]
                tv = validate(trial, owned, rules_, weather, excluded)
                if tv.ok:
                    picks, v = trial, tv
                    break
    return (picks, v) if v.ok else None


# --- job handler -------------------------------------------------------------


def run(db: Session, job: ProcessingJob, providers: StylistProviders | None) -> None:
    emit = Emitter(db.get_bind(), job)
    session = db.scalar(
        select(StylingSession).where(
            StylingSession.id == uuid.UUID(job.payload["session_id"]),
            StylingSession.user_id == job.user_id,
        )
    )
    if session is None or providers is None or job.attempts > job.max_attempts:
        why = "Session gone." if session is None else "Stylist not configured on this worker."
        emit.status("oops", None)
        emit.done()
        queue.mark_failed(db, job, why)
        return
    try:
        Turn(db, session, providers, emit).run(job.payload)
        queue.mark_completed(
            db, job, {"usage": getattr(getattr(providers.model, "usage", None), "calls", None)}
        )
        db.commit()
        emit.done()
    except Exception as exc:  # noqa: BLE001 - the user always gets an answer
        db.rollback()
        safe = str(exc) if isinstance(exc, StylistModelError) else type(exc).__name__
        log.exception("styling turn failed", extra={"error": safe})
        emit.status("oops", "Give me a sec…")
        session = db.get(StylingSession, session.id)
        msg = StylingMessage(
            user_id=job.user_id,
            session_id=session.id,
            role="mylo",
            content="Sorry, I tripped over my measuring tape there. Could you say that again?",
            payload={"error": True},
        )
        db.add(msg)
        db.flush()
        emit.message(msg)
        job = db.get(ProcessingJob, job.id)
        queue.mark_failed(db, job, f"Styling turn failed: {safe}"[:300])
        emit.done()


def cleanup_events(db: Session, older_than_hours: int = 24) -> int:
    cutoff = datetime.now(UTC) - timedelta(hours=older_than_hours)
    n = db.execute(delete(StylingEvent).where(StylingEvent.created_at < cutoff)).rowcount
    db.commit()
    return n or 0
