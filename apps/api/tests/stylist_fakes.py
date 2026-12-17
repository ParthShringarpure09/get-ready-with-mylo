# ruff: noqa: E501 - scripted data reads better unwrapped
"""A rule-based stand-in for the stylist agent, plus fake venue and weather
services. Deterministic, no network, no cost. Used by the tests and by
scripts/fake_worker.py for clicking through the UI.

The stand-in drives the real tools exactly as the model would (style
profile, wardrobe overview, searches, weather, check_outfit), so the tool
layer, the server's review and the validator are the real thing under test.
It only has to be a plausible stylist.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from mylo_api.stylist.lookups import Forecast, Place
from mylo_api.stylist.model import StylistModelError, Usage
from mylo_api.stylist.schemas import AgentAnswer, Look, StandIn, Visualisation

DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
GLASGOW_AREAS = {"merchant city", "finnieston", "west end", "southside", "city centre"}
PLACES = ["wonderbar", "merchant city", "finnieston", "west end", "glasgow"]
# occasion -> (label, formality, ranking words, tone)
OCCASIONS = [
    ("funeral", ("Funeral", 4, "black navy dark formal wool", "serious")),
    ("interview", ("Job interview", 4, "navy white shirt trousers smart", "neutral")),
    ("girls", ("Girls' night", 3, "black bodysuit going out silver gold", "playful")),
    ("date", ("Date", 3, "cream cashmere wool chocolate warm", "playful")),
    ("night out", ("Night out", 3, "black going out", "playful")),
    ("wedding", ("Wedding", 5, "suit dress formal", "playful")),
    ("dinner", ("Dinner", 3, "smart cream wool", "playful")),
    ("uni", ("Uni", 2, "jeans tee trainers casual", "neutral")),
    ("work", ("Work", 3, "shirt trousers smart", "neutral")),
]
AGAIN = ("another", "something else", "different", "not feeling", "don't like")


def _now(context: dict[str, Any]) -> datetime:
    try:
        return datetime.strptime(context["now"], "%A %d %B %Y, %H:%M")
    except (KeyError, ValueError):
        return datetime.now()


def _when(text: str, now: datetime) -> tuple[str | None, str | None, bool]:
    t = text.lower()
    day = None
    if "tomorrow" in t:
        day = now + timedelta(days=1)
    elif "tonight" in t or "today" in t:
        day = now
    else:
        for i, d in enumerate(DAYS):
            if d in t:
                ahead = (i - now.weekday()) % 7 or 7
                day = now + timedelta(days=ahead)
    m = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", t)
    if m:
        hour = int(m.group(1)) % 12 + (12 if m.group(3) == "pm" else 0)
        base = day or now
        when = base.replace(hour=hour, minute=int(m.group(2) or 0), second=0, microsecond=0)
        if day is None and when < now:
            when += timedelta(days=1)
        return when.strftime("%Y-%m-%dT%H:%M"), when.strftime("%Y-%m-%d"), True
    return None, day.strftime("%Y-%m-%d") if day else None, False


def _occasion(text: str):
    t = text.lower().replace("’", "'")
    for key, spec in OCCASIONS:
        if key in t:
            return spec
    return None


def _place(text: str) -> str | None:
    t = text.lower()
    for p in PLACES:
        if p in t:
            return p.title() if p != "wonderbar" else "Wonderbar"
    return None


@dataclass
class RuleStylistAgent:
    name: str = "stand-in"
    usage: Usage = field(default_factory=Usage)
    fail: bool = False  # raise like a failed request
    misbehave: bool = False  # slip a garment from nowhere into look 1 and never fix it
    tools: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    answers: list[AgentAnswer] = field(default_factory=list)
    reviews: list[str | None] = field(default_factory=list)

    def run(self, *, context, history, tools, run_tool, review) -> AgentAnswer:
        assert {t["name"] for t in tools} >= {"search_wardrobe", "check_outfit"}
        if self.fail:
            raise StylistModelError("agent: request failed (APITimeoutError)")

        def call(name: str, **kw: Any) -> dict[str, Any]:
            self.tools.append((name, kw))
            return json.loads(run_tool(name, json.dumps(kw)))

        answer = self._answer(context, history, call)
        feedback = review(answer)
        self.reviews.append(feedback)
        if feedback and not self.misbehave:  # fix it: keep only looks that pass
            answer.looks = [
                lk for lk in answer.looks if call("check_outfit", item_ids=lk.item_ids)["ok"]
            ]
            feedback = review(answer)
            self.reviews.append(feedback)
        self.answers.append(answer)
        return answer

    # ------------------------------------------------------------------------

    def _answer(self, context, history, call) -> AgentAnswer:
        text = history[-1]["content"] if history else ""
        t = text.lower()
        now = _now(context)
        again = bool(context.get("button_pressed")) or any(a in t for a in AGAIN)

        # Rules and exclusions first, so every check uses them.
        rule: dict[str, Any] = {}
        m = re.search(r"heels? (?:over|above|higher than) (\d+(?:\.\d+)?) ?cm", t)
        if m:
            rule["max_heel_cm"] = float(m.group(1))
        if "arms covered" in t or "cover my arms" in t:
            rule["cover_arms"] = True
        exclude = []
        for word in re.findall(r"\bno (\w+)", t):
            found = call("search_wardrobe", query=word, limit=5)["garments"]
            exclude += [g["id"] for g in found if word.rstrip("s") in g["title"].lower()]
        if rule or exclude:
            call("remember_for_this_chat", exclude_item_ids=exclude or None, **rule)

        spec = _occasion(text)
        label_so_far = context.get("occasion_so_far")
        if spec is None and label_so_far:
            spec = _occasion(label_so_far) or (label_so_far, 3, "", "playful")
        if spec is None:
            msg = (
                "Noted, and I'll stick to it in this chat. Want me to save it to your style rules?"
                if rule
                else "Tell me the occasion and I'll style you. Where are you off to?"
            )
            return AgentAnswer(
                message=msg,
                looks=[],
                worth_adding=[],
                question=None if rule else "Where are you off to?",
                occasion=None,
                tone="playful",
                saved_outfit_id=None,
            )
        label, formality, words, tone = spec
        place = _place(text) or context.get("place_so_far")
        label_full = (
            label
            if not place or label.lower() in ("uni", "work")
            else f"{label} {'in' if place.lower() in GLASGOW_AREAS | {'glasgow'} else 'at'} {place}"
        )
        if label_so_far and not _occasion(text):
            label_full = label_so_far

        call("get_style_profile")
        overview = call("wardrobe_overview")
        when_iso, date, time_known = _when(text, now)
        if not (when_iso or date) and context.get("forecast_for"):  # carry the time forward
            when_iso = context["forecast_for"][:16]
            time_known = when_iso[11:] != "12:00"
        weather = None
        if place:
            city = "Glasgow" if place.lower() in GLASGOW_AREAS else None
            w = call("get_weather", place=place, when=when_iso or date, city=city)
            weather = w if w.get("found") else None
        elif context.get("forecast_so_far"):
            weather = {"forecast": context["forecast_so_far"], "feels_like_c": None}
        feels = (weather or {}).get("feels_like_c")
        cold = feels is not None and feels <= 10
        wet = (weather or {}).get("precip_probability") or 0
        shown = (
            [i["id"] for lk in context.get("looks_on_screen") or [] for i in lk["items"]]
            if again
            else []
        )

        def search(slot: str, **kw) -> list[dict[str, Any]]:
            r = call(
                "search_wardrobe",
                slot=slot,
                query=words or None,
                exclude_ids=shown or None,
                limit=10,
                **kw,
            )
            found = r["garments"]
            if not found and shown:  # nothing new: allow repeats
                found = call("search_wardrobe", slot=slot, query=words or None, limit=10)[
                    "garments"
                ]
            self._blocked.setdefault(slot, r.get("matching_but_not_usable") or [])
            return sorted(found, key=lambda g: abs((g.get("formality") or formality) - formality))

        self._blocked: dict[str, list[dict[str, str]]] = {}
        slots = overview["by_slot"]
        tops = search("top") if "top" in slots else []
        bottoms = search("bottom") if "bottom" in slots else []
        ones = search("one_piece") if "one_piece" in slots else []
        shoes = search("shoes") if "shoes" in slots else []
        outers = search("outer") if "outer" in slots else []
        bags = search("bag") if "bag" in slots else []
        accs = search("accessory") if "accessory" in slots else []

        missing = []
        if not ones and not (tops and bottoms):
            if not tops:
                missing.append("a top")
            if not bottoms:
                missing.append("something for your legs (trousers, jeans or a skirt)")
            msg = (
                f"You don't have enough for a full outfit yet: you need {' and '.join(missing)}. "
                "Add a few pieces on the Wardrobe page and I'll style you."
            )
            return AgentAnswer(
                message=msg,
                looks=[],
                worth_adding=[],
                question=None,
                occasion=label_full,
                tone=tone,
                saved_outfit_id=None,
            )

        looks: list[Look] = []
        heroes: list[tuple[str, dict]] = [("top", g) for g in tops] + [
            ("one_piece", g) for g in ones
        ]
        if again and len(heroes) > 1:  # lead with a different hero than last time
            heroes = heroes[1:] + heroes[:1]
        # A proper coat for dressier plans, the camel one for a date if there is one.
        outers.sort(
            key=lambda g: (
                label == "Date" and "camel" not in g["title"].lower(),
                formality >= 3 and g["category"] != "Coats",
            )
        )
        coat = outers[0] if outers and (cold or wet >= 50 or formality >= 4) else None
        for kind, hero in heroes:
            if len(looks) >= 3:
                break
            n = len(looks)
            rest_b = (bottoms[n:] + bottoms[:n]) if kind == "top" else [None]
            rest_s = (shoes[n:] + shoes[:n]) or [None]
            done = False
            for b in rest_b:
                for sh in rest_s:
                    ids = [hero["id"]] + ([b["id"]] if b else []) + ([sh["id"]] if sh else [])
                    if coat:
                        ids.append(coat["id"])
                    if bags and formality >= 3:
                        ids.append(bags[0]["id"])
                    if accs and formality >= 3:
                        ids += [a["id"] for a in accs if a["category"] in ("Jewellery", "Belts")][
                            :1
                        ]
                    if call("check_outfit", item_ids=ids)["ok"]:
                        looks.append(self._look(label, ids, hero, coat, words, wet, tone, n))
                        done = True
                        break
                if done:
                    break
        if self.misbehave and looks:
            looks[0].item_ids = [*looks[0].item_ids, "00000000-0000-4000-8000-000000000000"]

        # Saved looks that already suit this.
        saved_id = None
        for s in call("get_saved_outfits")["saved_outfits"]:
            if label.lower() in (s.get("occasion") or "").lower():
                saved_id, saved_name = s["id"], s["name"]
                break

        said = label_full[:1].lower() + label_full[1:]  # "date at Wonderbar"
        parts = []
        if tone == "serious":
            parts.append(
                f"I'm sorry. Here {'are' if len(looks) > 1 else 'is'} {len(looks)} calm, respectful option{'s' if len(looks) > 1 else ''} from your wardrobe."
            )
        elif tone == "neutral":
            parts.append(
                f"Here {'are' if len(looks) > 1 else 'is'} {len(looks)} look{'s' if len(looks) > 1 else ''} for {said}."
            )
        else:
            parts.append(
                f"Ooh, {said}! Here {'are' if len(looks) > 1 else 'is'} {len(looks)} look{'s' if len(looks) > 1 else ''} from your wardrobe ✨"
            )
        for lk in looks[:1]:
            for s in lk.stand_ins:
                if s.used_item_id:
                    used = next(g for g in outers if g["id"] == s.used_item_id)
                    parts.append(
                        f"You don't have a {s.wanted}, so I used your {used['title'].lower()}."
                    )
        top_blocked = self._blocked.get("top") or []
        if top_blocked:
            b = top_blocked[0]
            parts.append(f"{b['title']} is {b['is']}, so I left it out.")
        if weather and weather.get("forecast"):
            parts.append(f"It'll be {weather['forecast']}.")
        if saved_id:
            parts.append(f"Your '{saved_name}' look would work here too.")
        worth = [s.wanted for lk in looks[:1] for s in lk.stand_ins][:1]
        if worth:
            parts.append(f"Worth adding to your wardrobe: a {worth[0]}.")
        question = None
        if (
            label == "Date"
            and place
            and not time_known
            and not context.get("questions_already_asked_for")
        ):
            question = "What time's the date?"
            parts.append(question)
        return AgentAnswer(
            message=" ".join(parts),
            looks=looks,
            worth_adding=worth,
            question=question,
            occasion=label_full,
            tone=tone,
            saved_outfit_id=saved_id,
        )

    def _look(self, label, ids, hero, coat, words, wet, tone, n) -> Look:
        stand_ins = []
        if coat and label == "Date" and "camel" not in coat["title"].lower():
            stand_ins.append(StandIn(wanted="camel overcoat", used_item_id=coat["id"]))
        tips = ["Tuck the front of your top in to define the waist."]
        if label == "Date" and coat:
            tips.append("Offer your coat if it gets cold on the walk.")
        if wet >= 50:
            tips.append("Take an umbrella: rain is likely.")
        names = ["The classic", "The easy one", "The wildcard"]
        return Look(
            name=names[n]
            if tone != "serious"
            else ["Quiet and dark", "Simple and smart", "Plain and warm"][n],
            item_ids=ids,
            why=f"Built around your {hero['title'].lower()}: the colours stay close, so it reads polished.",
            tips=tips[:4],
            how_to_wear=Visualisation(
                tuck="front", sleeves="as_is", layers_open=bool(coat), notes=[]
            ),
            stand_ins=stand_ins,
        )


@dataclass
class FakePlaces:
    calls: list[tuple[str, str | None]] = field(default_factory=list)
    known: dict[str, tuple[str, str]] = field(
        default_factory=lambda: {
            "wonderbar": ("bar", "Glasgow"),
            "merchant city": ("quarter", "Glasgow"),
            "glasgow": ("city", "Glasgow"),
        }
    )

    def find(self, query: str, city: str | None) -> Place | None:
        self.calls.append((query, city))
        k = query.lower()
        if k not in self.known:
            return None
        kind, town = self.known[k]
        return Place(
            name=query, kind=kind, address=f"{query}, {town}", city=town, lat=55.86, lon=-4.25,
            source="fake map", fetched_at=datetime.now(UTC).isoformat(), is_venue=kind == "bar",
        )  # fmt: skip


@dataclass
class FakeWeather:
    feels_like_c: float = 4.0
    precip_probability: int = 70
    calls: list[datetime] = field(default_factory=list)

    def forecast(self, lat: float, lon: float, when: datetime) -> Forecast | None:
        self.calls.append(when)
        return Forecast(
            at=when.strftime("%Y-%m-%dT%H:00"), timezone="Europe/London", temperature_c=self.feels_like_c + 3,
            feels_like_c=self.feels_like_c, precip_probability=self.precip_probability, precip_mm=0.8,
            wind_kmh=18, summary="light rain" if self.precip_probability >= 50 else "cloudy",
            source="fake weather", fetched_at=datetime.now(UTC).isoformat(),
        )  # fmt: skip
