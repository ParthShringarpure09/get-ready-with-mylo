# ruff: noqa: E501 - scripted data reads better unwrapped
"""A rule-based stand-in for the stylist's language model, plus fake venue
and weather services. Deterministic, no network, no cost. Used by the tests
and by scripts/fake_worker.py for clicking through the UI.

It only has to be plausible; the pipeline around it (retrieval, the
validator, the repair step, the events) is the real thing under test.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from mylo_api.stylist.lookups import Forecast, Place
from mylo_api.stylist.schemas import Brief, Question, StatedRules, Understanding, Visualisation

DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
GLASGOW_AREAS = {"merchant city", "finnieston", "west end", "southside", "city centre"}
YES = ("yes", "go for it", "build", "love it", "do it", "sounds good", "perfect", "go on", "yep")


def _now(payload: dict[str, Any]) -> datetime:
    try:
        return datetime.strptime(payload["now"], "%A %d %B %Y, %H:%M")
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


@dataclass
class RuleStylistModel:
    name: str = "stand-in"
    calls: list[str] = field(default_factory=list)
    replies: list[dict[str, Any]] = field(default_factory=list)
    fail_on: str | None = None  # step name to raise on, for error tests

    def _check(self, step: str) -> None:
        self.calls.append(step)
        if self.fail_on == step:
            from mylo_api.stylist.model import StylistModelError

            raise StylistModelError(f"{step}: request failed (APITimeoutError)")

    # understand --------------------------------------------------------------

    def understand(self, p: dict[str, Any]) -> Understanding:
        self._check("understand")
        raw = p["message"]
        t = raw.lower()
        so_far = p.get("request_so_far") or {}
        now = _now(p)
        occasion = label = venue = area = city = None
        tone = so_far.get("tone") or "playful"
        intent = "smalltalk"
        rules = None
        heel = re.search(r"(\d+(?:\.\d+)?)\s*cm", t)
        if "heel" in t and heel or "arms" in t and ("cover" in t or "covered" in t):
            rules = StatedRules(
                max_heel_cm=float(heel.group(1)) if heel else None,
                cover_arms=True if "arms" in t else None,
                avoid_colours=[],
            )
        if "date" in t:
            occasion, tone = "date", "playful"
        elif "girls" in t or "night out" in t:
            occasion, tone = "girls' night", "playful"
        elif "funeral" in t or "memorial" in t:
            occasion, tone = "funeral", "serious"
        elif "interview" in t:
            occasion = "interview"
            tone = (
                "serious"
                if any(w in t for w in ("bad week", "nervous", "stress", "awful"))
                else "neutral"
            )
        elif "uni" in t or "lecture" in t:
            occasion, tone = "uni", "neutral"
        elif "wedding" in t:
            occasion, tone = "wedding guest", "playful"
        m = re.search(r"\bat ([A-Z][\w'&]+(?: [A-Z][\w'&]+)*)", raw)
        if m and m.group(1).lower() not in DAYS:
            venue = m.group(1)
        m = re.search(r"\bin ([A-Z][\w']+(?: [A-Z][\w']+)*)", raw)
        if m:
            area = m.group(1)
        if "glasgow" in t or (area and area.lower() in GLASGOW_AREAS):
            city = "Glasgow"
            if area and area.lower() == "glasgow":
                area = None
        when_local, date_local, time_known = _when(raw, now)
        brief = p.get("brief_pitched")
        if occasion and occasion != so_far.get("occasion"):
            intent = "new_request"
        elif brief and any(w in t for w in YES) and not occasion:
            intent = "accept"
        elif p.get("outfit_shown") and "another" in t:
            intent = "another_look"
        elif brief and any(
            w in t for w in ("don't like", "not feeling", "something else", "different", "nah")
        ):
            intent = "reject"
        elif brief and any(w in t for w in ("more casual", "dressier", "no jeans", "instead")):
            intent = "change"
        elif rules and not occasion:
            intent = "rule"
        elif so_far and (when_local or time_known or p.get("already_asked")):
            intent = "answer"
        elif occasion:
            intent = "new_request"
        if occasion:
            label = (
                occasion[:1].upper()
                + occasion[1:]
                + (f" at {venue}" if venue else f" in {area}" if area else "")
            )
        occ = occasion or so_far.get("occasion")
        known_time = time_known or so_far.get("time_known")
        question = None
        if not p.get("already_asked") and intent in ("new_request", "answer"):
            if occ == "date" and not known_time:
                question = Question(about="time", text="What time's the date?")
            elif occ == "girls' night" and "theme" not in t and "no theme" not in t:
                question = Question(
                    about="theme", text="Is there a theme or a colour for the group?"
                )
        cues = [w for w in ("dressy", "cosy", "relaxed", "sparkle", "burgundy") if w in t]
        return Understanding(
            intent=intent,
            occasion=occasion,
            label=label,
            venue=venue,
            area=area,
            city=city,
            when_local=when_local,
            date_local=date_local,
            time_known=time_known,
            vibe_cues=cues,
            dress_code="unknown",
            tone=tone,
            question=question,
            change_request=raw if intent in ("change", "reject") else None,
            exclusions=re.findall(r"not (?:the|my) ([a-z ]+?)(?:[,.!]|$)", t),
            stated_rules=rules,
        )

    # plan --------------------------------------------------------------------

    def plan(self, p: dict[str, Any]) -> Brief:
        self._check("plan")
        req = p.get("request") or {}
        occ = req.get("occasion") or "day out"
        facts = p.get("facts") or {}
        forecast = facts.get("forecast") or {}
        wet = (forecast.get("precip_probability") or 0) >= 50
        cold = (
            forecast.get("feels_like_c") if forecast.get("feels_like_c") is not None else 12
        ) <= 10
        fb = (p.get("feedback") or "").lower()
        saved = [
            s
            for s in p.get("saved_outfits") or []
            if occ.split()[0] in (s["occasion"] + s["name"]).lower()
        ]
        S = lambda slot, garment, cats, cols, pr="must", st=None: {  # noqa: E731
            "slot": slot, "garment": garment, "categories": cats, "colours": cols, "priority": pr, "styling": st,
        }  # fmt: skip
        extras = []
        if occ == "date":
            slots = [
                S(
                    "top",
                    "cream knit",
                    ["Knitwear", "Polo shirts", "Shirts"],
                    ["cream", "beige", "white"],
                    st="front tuck",
                ),
                S(
                    "bottom",
                    "chocolate trousers",
                    ["Trousers", "Jeans"],
                    ["brown", "beige", "navy"],
                ),
                S(
                    "outer",
                    "camel overcoat",
                    ["Coats", "Jackets"],
                    ["beige", "brown"],
                    "must" if cold else "nice",
                ),
                S("shoes", "tan chelsea boots", ["Boots", "Formal shoes"], ["brown", "beige"]),
                S("accessory", "brown belt to match the boots", ["Belts"], ["brown"], "nice"),
            ]
            brief = dict(
                title="Warm neutrals for a date", vibe="warm, soft, quietly polished",
                palette=["cream", "beige", "brown"], formality=3, structure="separates",
                fallbacks=["camel overcoat", "any warm brown or beige coat", "your darkest coat to frame the neutrals"],
                rules=["A front tuck and high-rise trousers lengthen your line."],
                pitch="Warm neutrals: a soft cream knit, rich chocolate trousers and a camel coat over the top. Cosy, polished and easy to talk in.",
            )  # fmt: skip
            extras.append("Offer your coat if your date gets cold on the walk home.")
        elif occ == "girls' night":
            slots = [
                S(
                    "top",
                    "burgundy bodysuit",
                    ["Tops and blouses", "Shirts", "Knitwear"],
                    ["burgundy", "purple"],
                ),
                S("bottom", "black trousers", ["Trousers", "Skirts"], ["black"]),
                S("shoes", "black block heels", ["Heels", "Boots"], ["black"]),
                S("bag", "crossbody bag", ["Bags"], ["silver", "gold", "black"]),
                S("accessory", "metallic earrings", ["Jewellery"], ["gold", "silver"], "nice"),
                S(
                    "outer",
                    "black blazer",
                    ["Suit jackets and blazers", "Jackets"],
                    ["black"],
                    "must" if cold else "nice",
                ),
            ]
            brief = dict(
                title="Burgundy statement night out", vibe="bold, sleek, dance-ready",
                palette=["burgundy", "black", "silver"], formality=3, structure="separates",
                fallbacks=["burgundy bodysuit", "wine or plum top", "all black with a metallic accent"],
                rules=["High-waisted black trousers make one long, sleek line."],
                pitch="A burgundy statement on top, sleek black below, a crossbody to keep your hands free for dancing.",
            )  # fmt: skip
            extras.append("A crossbody keeps your hands free all night.")
        elif occ == "funeral":
            slots = [
                S(
                    "top",
                    "plain dark shirt or knit",
                    ["Shirts", "Knitwear", "Tops and blouses"],
                    ["black", "navy", "grey"],
                ),
                S(
                    "bottom",
                    "dark tailored trousers",
                    ["Trousers", "Suit trousers", "Skirts"],
                    ["black", "navy", "grey"],
                ),
                S(
                    "outer",
                    "dark coat",
                    ["Coats", "Suit jackets and blazers"],
                    ["black", "navy", "grey"],
                    "must" if cold else "nice",
                ),
                S("shoes", "plain dark shoes", ["Formal shoes", "Boots"], ["black", "brown"]),
            ]
            brief = dict(
                title="Quiet and respectful", vibe="simple, dark, respectful",
                palette=["black", "navy", "grey"], formality=4, structure="separates",
                fallbacks=["black", "navy", "charcoal"], rules=[],
                pitch="Something simple and dark: a plain top, tailored trousers and a dark coat. Nothing to think about on the day.",
            )  # fmt: skip
        else:
            slots = [
                S("top", "easy top", ["T-shirts", "Shirts", "Knitwear"], ["white", "navy", "grey"]),
                S("bottom", "trousers or jeans", ["Jeans", "Trousers"], ["blue", "navy", "black"]),
                S("shoes", "comfortable shoes", ["Trainers", "Boots"], ["white", "black"]),
                S(
                    "outer",
                    "jacket",
                    ["Jackets", "Coats"],
                    ["navy", "black"],
                    "must" if cold else "nice",
                ),
            ]
            brief = dict(
                title=f"Easy look for {occ}", vibe="relaxed and put-together",
                palette=["white", "navy", "grey"], formality=2, structure="separates",
                fallbacks=["any neutral top"], rules=[],
                pitch="Relaxed and put-together: an easy top, good trousers and comfortable shoes.",
            )  # fmt: skip
        if "casual" in fb:
            brief["formality"] = max(1, brief["formality"] - 1)
            brief["pitch"] = "A more relaxed take: " + brief["pitch"]
        elif fb:
            brief["pitch"] = "A fresh direction: " + brief["pitch"]
        if wet:
            extras.append("Take an umbrella: rain is likely.")
        return Brief(
            **brief, slots=slots, extras=extras, suggest_saved_id=saved[0]["id"] if saved else None
        )

    # style -------------------------------------------------------------------

    def style(self, p: dict[str, Any], schema):
        self._check("style")
        cands = p["candidates"]
        brief = p["brief"]
        feedback = p.get("feedback") or ""
        fields: dict[str, Any] = {}
        skip = 1 if feedback.startswith("Problems") else 0  # try the next ones after a failure
        for slot in schema.model_fields:
            if not slot.endswith(("_id", "_ids")):
                continue
            name = slot.rsplit("_", 1)[0]
            ids = [c["id"] for c in cands.get(name, [])]
            if slot.endswith("_ids"):
                fields[slot] = ids[skip : skip + (2 if name == "accessory" else 1)] or []
            else:
                fields[slot] = ids[skip] if len(ids) > skip else (ids[0] if ids else "none")
        if (
            fields.get("one_piece_id", "none") != "none"
            and fields.get("top_ids")
            and fields.get("bottom_id") not in (None, "none")
        ):
            fields["one_piece_id"] = "none"
        if (
            brief.get("structure") != "one_piece"
            and "one_piece_id" in fields
            and fields.get("bottom_id", "none") != "none"
        ):
            fields["one_piece_id"] = "none"
        tips = list(brief.get("extras") or [])
        if any("belt" in (c.get("title") or "").lower() for c in cands.get("accessory", [])):
            tips.append("Match the belt to your boots.")
        return schema(
            **fields,
            explanation=f"{brief['vibe'].capitalize()}: the colours sit together and the shape stays long and easy.",
            tips=tips[:4],
            visualisation=Visualisation(tuck="front" if "date" in brief["title"].lower() else "none", sleeves="as_is", layers_open=True, notes=[]),
            revise_brief=None,
        )  # fmt: skip

    # reply -------------------------------------------------------------------

    def reply(self, facts: dict[str, Any]) -> Iterator[str]:
        self._check("reply")
        self.replies.append(facts)
        s, serious = facts["situation"], facts.get("tone") == "serious"
        occ = facts.get("occasion") or "that"
        opener = (
            "" if serious or not facts.get("first_message") else f"Ooh, {occ.lower()}? I love it. "
        )
        if s == "question":
            text = opener + facts["question"]
        elif s == "pitch":
            text = (
                (opener if not serious else "")
                + facts["pitch"]
                + " Shall I put it together from your wardrobe?"
            )
        elif s == "outfit":
            bits = [
                ("Here's another look. " if facts.get("another_look") else "Here's your look")
                + ("." if serious else " ✨")
            ]
            for st in facts.get("stand_ins") or []:
                if st["blocked"]:
                    bits.append(
                        f"Your {st['blocked'].lower()} is {st['blocked_because']}, so I used your {st['used'].lower()}."
                    )
                else:
                    bits.append(
                        f"You don't have a {st['wanted']}, so I used your {st['used'].lower()}."
                    )
            if facts.get("saved_outfit_that_fits"):
                bits.append(f"Your '{facts['saved_outfit_that_fits']}' look would work here too.")
            if facts.get("worth_adding"):
                bits.append("Worth adding to your wardrobe: a " + facts["worth_adding"][0] + ".")
            text = " ".join(bits)
        elif s == "too_small":
            text = (
                "Your wardrobe's a little light for a full outfit just yet: I'm missing "
                + " and ".join(facts["missing"])
                + ". Add a few pieces on the Wardrobe page and I'll style you properly."
            )
        elif s == "rule":
            text = (
                "Noted, and I'll stick to it in this chat. Want me to save it to your style rules?"
            )
        else:
            text = "Tell me the occasion and I'll style you."
        yield from re.split(r"(\s+)", text)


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
