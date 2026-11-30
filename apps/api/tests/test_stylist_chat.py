# ruff: noqa: E501 - long scenario assertions read better unwrapped
"""The Personal Stylist end to end: chat -> job -> pipeline -> events ->
outfit, with the rule-based stand-in model and fake venue/weather services.
Covers the acceptance scenarios from the 30 Nov 2026 brief."""

from __future__ import annotations

import re
import uuid

import pytest
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.orm import Session

from api_helpers import API
from capture_helpers import FakeAnalyzer, FakeGenerator, FakeImageEmbedder, FakeTextEmbedder
from mylo_api.intelligence.providers import Providers
from mylo_api.stylist import chat
from mylo_api.stylist.pipeline import StylistProviders
from mylo_api.stylist.schemas import style_schema
from mylo_api.worker import run_once
from stylist_fakes import FakePlaces, FakeWeather, RuleStylistModel
from stylist_helpers import DATE_WARDROBE, GIRLS_WARDROBE, add, fill

EMOJI = re.compile("[\U0001f300-\U0001faff✨]")


class Stylist:
    def __init__(self, engine, storage):
        self.engine, self.storage = engine, storage
        self.model = RuleStylistModel()
        self.places = FakePlaces()
        self.weather = FakeWeather()

    def work(self) -> int:
        providers = Providers(
            FakeAnalyzer(), FakeGenerator(), FakeTextEmbedder(), FakeImageEmbedder()
        )
        providers.stylist = StylistProviders(self.model, self.places, self.weather, None)
        n = 0
        for _ in range(5):
            with Session(bind=self.engine, expire_on_commit=False) as db:
                if not run_once(db, providers, self.storage, "pytest-stylist", ("STYLING_TURN",)):
                    break
            n += 1
        return n

    def session(self, me) -> str:
        r = me.client.post(f"{API}/stylist/sessions")
        assert r.status_code == 201, r.text
        return r.json()["id"]

    def say(self, me, sid: str, text_: str) -> dict:
        r = me.client.post(f"{API}/stylist/sessions/{sid}/messages", json={"text": text_})
        assert r.status_code == 202, r.text
        return self._finish(me, sid, r.json()["turn_id"])

    def act(self, me, sid: str, action: str) -> dict:
        r = me.client.post(f"{API}/stylist/sessions/{sid}/actions", json={"type": action})
        assert r.status_code == 202, r.text
        return self._finish(me, sid, r.json()["turn_id"])

    def _finish(self, me, sid, turn_id) -> dict:
        assert self.work() == 1
        events = me.client.get(
            f"{API}/stylist/turns/{turn_id}/events", params={"stream": "false"}
        ).json()
        view = me.client.get(f"{API}/stylist/sessions/{sid}").json()
        last = view["messages"][-1]
        assert last["role"] == "mylo"
        return {"events": events, "view": view, "last": last, "turn_id": turn_id}


@pytest.fixture
def stylist(api, test_db_engine, storage):
    chat.turn_limiter.reset()
    yield Stylist(test_db_engine, storage)
    chat.turn_limiter.reset()


def states(events) -> list[str]:
    return [e["data"]["state"] for e in events if e["type"] == "status"]


def slots(outfit) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for s in outfit["slots"]:
        out.setdefault(s["slot"], []).append(s["title"])
    return out


# --- acceptance: the date at Wonderbar -------------------------------------------


def test_date_at_wonderbar(api, stylist, test_db_engine) -> None:
    me = api.sign_up_and_in()
    fill(me, DATE_WARDROBE)
    sid = stylist.session(me)

    # Time missing: Mylo asks for it, and only for it.
    r = stylist.say(me, sid, "I've got a date at Wonderbar in Glasgow on Friday!")
    assert r["last"]["content"].endswith("What time's the date?")
    assert r["last"]["payload"]["question"] is True
    assert "outfit" not in r["last"]

    # Answer: venue and weather are looked up for that place and hour, then a pitch.
    r = stylist.say(me, sid, "9pm")
    assert stylist.places.calls[0][0] == "Wonderbar"
    assert stylist.weather.calls and stylist.weather.calls[-1].hour == 21
    assert "Warm neutrals" in r["last"]["content"]
    assert r["last"]["payload"]["quick"] == ["Yes, build it", "Something different"]
    assert states(r["events"])[:2] == ["researching", "researching"]
    assert "crafting" in states(r["events"])
    assert len([m for m in r["view"]["messages"] if (m["payload"] or {}).get("question")]) == 1

    r = stylist.act(me, sid, "accept")
    outfit = r["last"]["outfit"]
    s = slots(outfit)
    assert s["top"] == ["Cream cashmere jumper"]
    assert s["bottom"] == ["Chocolate wool trousers"]
    assert s["shoes"] == ["Tan suede chelsea boots"]
    assert s["outer"] == ["Navy wool overcoat"]  # no camel coat: flagged fallback
    gap = next(g for g in outfit["gaps"] if g["slot"] == "outer")
    assert gap["wanted"] == "camel overcoat" and gap["used_title"] == "Navy wool overcoat"
    assert gap["outcome"] == "not_owned"
    assert (
        "You don't have a camel overcoat, so I used your navy wool overcoat."
        in r["last"]["content"]
    )
    assert any("Offer your coat" in t for t in outfit["tips"])
    assert any("umbrella" in t.lower() for t in outfit["tips"])
    assert "Worth adding to your wardrobe: a camel overcoat." in r["last"]["content"]
    assert [x for x in states(r["events"]) if x in ("searching", "hmm", "tailoring", "reveal")] == [
        "searching",
        "hmm",
        "tailoring",
        "reveal",
    ]
    assert r["events"][-1]["type"] == "done"

    # The brief is a stored, inspectable object, with where its facts came from.
    with Session(test_db_engine) as db:
        brief, status = db.execute(
            text(
                "SELECT brief, status FROM app.styling_briefs WHERE session_id = :s ORDER BY version DESC"
            ),
            {"s": sid},
        ).first()
        ctx = db.execute(
            text(
                "SELECT weather_snapshot, weather_source, location FROM app.contexts WHERE user_id = :u"
            ),
            {"u": me.user_id},
        ).first()
    assert status == "ACCEPTED" and brief["palette"] == ["cream", "beige", "brown"]
    assert any("lengthen" in r_ for r_ in brief["rules"])  # proportion, positively
    assert (
        brief["facts"]["forecast"]["source"] == "fake weather"
        and brief["facts"]["forecast"]["fetched_at"]
    )
    assert ctx[1] == "fake weather" and ctx[2]["name"] == "Wonderbar"


# --- acceptance: girls' night in Merchant City ------------------------------------


def test_girls_night_merchant_city(api, stylist) -> None:
    me = api.sign_up_and_in()
    fill(me, GIRLS_WARDROBE)
    me.client.put(f"{API}/stylist/profile", json={"max_heel_cm": 5, "cover_arms": True})
    sid = stylist.session(me)

    r = stylist.say(me, sid, "Girls' night in Merchant City on Saturday at 8pm")
    assert r["last"]["content"].endswith("Is there a theme or a colour for the group?")
    r = stylist.say(me, sid, "No theme, just dressy")
    assert "burgundy" in r["last"]["content"].lower()
    r = stylist.act(me, sid, "accept")
    outfit = r["last"]["outfit"]
    s = slots(outfit)
    # Burgundy statement -> plum (sleeveless: breaks "arms covered") -> all black + metallic.
    assert s["top"] == ["Black long-sleeve bodysuit"]
    top_gap = next(g for g in outfit["gaps"] if g["slot"] == "top")
    assert top_gap["outcome"] == "rule" and top_gap["blocked_title"] == "Plum satin camisole"
    assert s["shoes"] == ["Black block-heel ankle boots"]  # 4 cm, never the stilettos
    assert s["bag"] == ["Silver crossbody bag"]
    assert "Gold hoop earrings" in s.get("accessory", [])
    assert "Black stiletto heels" not in str(s) and "Plum satin camisole" not in str(s)
    assert any("umbrella" in t.lower() for t in outfit["tips"])


# --- other journeys ----------------------------------------------------------------


def test_tiny_wardrobe_gets_gaps_not_made_up_clothes(api, stylist) -> None:
    me = api.sign_up_and_in()
    add(me, "White tee", "T-shirts", "white", "#ffffff", {})
    sid = stylist.session(me)
    r = stylist.say(me, sid, "Uni tomorrow at 10am in Glasgow")
    assert r["last"]["payload"]["quick"]  # pitched
    r = stylist.act(me, sid, "accept")
    assert "outfit" not in r["last"] or not r["last"].get("outfit")
    assert r["last"]["payload"]["link"]["href"] == "/wardrobe"
    assert "something for your legs" in r["last"]["content"]


def test_empty_wardrobe(api, stylist) -> None:
    me = api.sign_up_and_in()
    sid = stylist.session(me)
    stylist.say(me, sid, "Uni tomorrow at 10am")
    r = stylist.act(me, sid, "accept")
    assert r["last"]["payload"]["link"]["href"] == "/wardrobe"
    with Session(stylist.engine) as db:
        n = db.execute(
            text("SELECT count(*) FROM app.outfits WHERE user_id = :u"), {"u": me.user_id}
        ).scalar()
    assert n == 0


def test_serious_occasion_has_no_jokes(api, stylist) -> None:
    me = api.sign_up_and_in()
    fill(me, DATE_WARDROBE)
    sid = stylist.session(me)
    r = stylist.say(me, sid, "I have a funeral on Thursday at 11am in Glasgow")
    assert r["last"]["payload"]["quick"]  # time given: no question, straight to the pitch
    assert not EMOJI.search(r["last"]["content"]) and "Ooh" not in r["last"]["content"]
    assert stylist.model.replies[-1]["tone"] == "serious"
    r = stylist.act(me, sid, "accept")
    assert not EMOJI.search(r["last"]["content"])


def test_rejecting_the_look_offers_another(api, stylist, test_db_engine) -> None:
    me = api.sign_up_and_in()
    fill(me, DATE_WARDROBE)
    sid = stylist.session(me)
    stylist.say(me, sid, "Date at Wonderbar in Glasgow tonight at 9pm")
    first = stylist.act(me, sid, "accept")["last"]["outfit"]
    r = stylist.say(me, sid, "Hmm, not feeling it, something else?")
    second = r["last"]["outfit"]
    assert second["id"] != first["id"]
    assert {x["item_id"] for x in second["slots"]} != {x["item_id"] for x in first["slots"]}
    with Session(test_db_engine) as db:
        ev = (
            db.execute(
                text("SELECT event_type FROM app.feedback_events WHERE outfit_id = :o"),
                {"o": first["id"]},
            )
            .scalars()
            .all()
        )
    assert ev == ["DISLIKED"]


def test_refresh_mid_conversation(api, stylist) -> None:
    me = api.sign_up_and_in()
    fill(me, DATE_WARDROBE)
    sid = stylist.session(me)
    stylist.say(me, sid, "Date at Wonderbar in Glasgow tonight at 9pm")
    r = me.client.post(f"{API}/stylist/sessions/{sid}/actions", json={"type": "accept"})
    turn = r.json()["turn_id"]
    # Refresh while the turn is queued: the chat is all there, and the turn too.
    view = me.client.get(f"{API}/stylist/sessions/{sid}").json()
    assert view["turn"]["id"] == turn and view["messages"][-1]["content"] == "Yes, build it"
    assert (
        me.client.post(f"{API}/stylist/sessions/{sid}/actions", json={"type": "accept"}).status_code
        == 409
    )
    assert (
        me.client.get(f"{API}/stylist/turns/{turn}/events", params={"stream": "false"}).json() == []
    )
    stylist.work()
    events = me.client.get(f"{API}/stylist/turns/{turn}/events", params={"stream": "false"}).json()
    # Resume from part-way: only later events come back.
    later = me.client.get(
        f"{API}/stylist/turns/{turn}/events", params={"stream": "false", "after": events[2]["id"]}
    ).json()
    assert later == events[3:]
    view = me.client.get(f"{API}/stylist/sessions/{sid}").json()
    assert view["turn"] is None and view["messages"][-1]["outfit"]["slots"]
    # The stream itself (Server-Sent Events) replays and ends with done.
    with me.client.stream("GET", f"{API}/stylist/turns/{turn}/events") as resp:
        assert resp.headers["content-type"].startswith("text/event-stream")
        body = "".join(resp.iter_text())
    assert (
        "event: status" in body and "event: message" in body and body.rstrip().endswith("data: {}")
    )


def test_swap_and_save_feed_learning(api, stylist, test_db_engine) -> None:
    me = api.sign_up_and_in()
    ids = fill(me, DATE_WARDROBE)
    sid = stylist.session(me)
    stylist.say(me, sid, "Date at Wonderbar in Glasgow tonight at 9pm")
    outfit = stylist.act(me, sid, "accept")["last"]["outfit"]
    opts = me.client.get(
        f"{API}/stylist/outfits/{outfit['id']}/swap-options", params={"slot": "top"}
    ).json()
    titles = [o["title"] for o in opts]
    assert "Camel knit polo" in titles and "Cream cashmere jumper" not in titles
    r = me.client.post(
        f"{API}/stylist/outfits/{outfit['id']}/swap",
        json={"slot": "top", "item_id": ids["Camel knit polo"]},
    )
    assert r.status_code == 200, r.text
    new = r.json()["outfit"]
    assert (
        slots(new)["top"] == ["Camel knit polo"]
        and r.json()["message"]["outfit"]["id"] == new["id"]
    )
    # An invalid swap is refused: shorts don't exist, a coat isn't a top.
    bad = me.client.post(
        f"{API}/stylist/outfits/{new['id']}/swap",
        json={"slot": "top", "item_id": ids["Navy wool overcoat"]},
    )
    assert bad.status_code == 422
    for _ in range(2):
        me.client.post(f"{API}/outfits/{new['id']}/save", json={"name": "Friday drinks"})
        me.client.post(f"{API}/outfits/{new['id']}/worn")
    with Session(test_db_engine) as db:
        rows = db.execute(
            text(
                "SELECT preference_key, provenance FROM app.preference_profiles"
                " WHERE user_id = :u AND effective_to IS NULL"
            ),
            {"u": me.user_id},
        ).all()
        events = (
            db.execute(
                text("SELECT event_type FROM app.feedback_events WHERE user_id = :u"),
                {"u": me.user_id},
            )
            .scalars()
            .all()
        )
    assert {"SWAPPED", "SELECTED", "SAVED", "WORN"} <= set(events)
    assert ("inferred:colour:beige", "INFERRED") in {(r[0], r[1]) for r in rows}


def test_saved_outfit_is_suggested_and_a_fresh_one_built(api, stylist) -> None:
    me = api.sign_up_and_in()
    fill(me, DATE_WARDROBE)
    sid = stylist.session(me)
    stylist.say(me, sid, "Date at Wonderbar in Glasgow tonight at 9pm")
    first = stylist.act(me, sid, "accept")["last"]["outfit"]
    me.client.post(f"{API}/outfits/{first['id']}/save", json={"name": "Friday drinks"})
    sid2 = stylist.session(me)
    stylist.say(me, sid2, "Another date tomorrow at 8pm at Wonderbar in Glasgow")
    r = stylist.act(me, sid2, "accept")
    assert r["last"]["payload"]["saved_hint"]["name"] == "Friday drinks"
    assert "Your 'Friday drinks' look would work here too." in r["last"]["content"]
    assert r["last"]["outfit"]["id"] != first["id"]


def test_rule_stated_in_chat_applies_and_is_offered(api, stylist) -> None:
    me = api.sign_up_and_in()
    fill(me, GIRLS_WARDROBE)
    sid = stylist.session(me)
    r = stylist.say(
        me, sid, "Just so you know, I never wear heels over 5cm and I like my arms covered"
    )
    assert r["last"]["payload"]["rule_offer"] == {"max_heel_cm": 5.0, "cover_arms": True}
    assert (
        me.client.get(f"{API}/stylist/profile").json()["max_heel_cm"] is None
    )  # only if they say so


def test_validation_is_final_even_if_the_model_misbehaves(api, stylist) -> None:
    # The style schema only admits retrieved ids...
    schema = style_schema({"top": ["a"], "bottom": ["b"]})
    with pytest.raises(ValidationError):
        schema(top_ids=[str(uuid.uuid4())], bottom_id="b", explanation="", tips=[],
               visualisation={"tuck": "none", "sleeves": "as_is", "layers_open": False, "notes": []},
               revise_brief=None)  # fmt: skip

    # ...and a model that keeps choosing a broken outfit gets repaired, not shown.
    class Stubborn(RuleStylistModel):
        def style(self, p, schema):
            out = super().style(p, schema)
            if "outer_id" in schema.model_fields:
                out.outer_id = "none"  # 4°C and no coat: invalid
            return out

    me = api.sign_up_and_in()
    fill(me, DATE_WARDROBE)
    stylist.model = Stubborn()
    sid = stylist.session(me)
    stylist.say(me, sid, "Date at Wonderbar in Glasgow tonight at 9pm")
    outfit = stylist.act(me, sid, "accept")["last"]["outfit"]
    assert slots(outfit).get("outer")  # the repair added the coat the weather needs
    assert stylist.model.calls.count("style") == 2  # one retry with the problems first


def test_a_failed_turn_still_answers(api, stylist, test_db_engine) -> None:
    me = api.sign_up_and_in()
    fill(me, DATE_WARDROBE)
    stylist.model.fail_on = "plan"
    sid = stylist.session(me)
    r = stylist.say(me, sid, "Date at Wonderbar in Glasgow tonight at 9pm")
    assert r["last"]["payload"]["error"] is True
    assert "oops" in states(r["events"]) and r["events"][-1]["type"] == "done"
    with Session(test_db_engine) as db:
        status = db.execute(
            text("SELECT status FROM app.processing_jobs WHERE id = :j"), {"j": r["turn_id"]}
        ).scalar()
    assert status == "FAILED"


def test_chats_are_private(api, stylist) -> None:
    me = api.sign_up_and_in()
    fill(me, DATE_WARDROBE[:3])
    sid = stylist.session(me)
    r = me.client.post(
        f"{API}/stylist/sessions/{sid}/messages", json={"text": "Date tonight at 9pm"}
    )
    turn = r.json()["turn_id"]
    other = api.sign_up_and_in()
    assert other.client.get(f"{API}/stylist/sessions/{sid}").status_code == 404
    assert (
        other.client.post(f"{API}/stylist/sessions/{sid}/messages", json={"text": "hi"}).status_code
        == 404
    )
    assert (
        other.client.post(
            f"{API}/stylist/sessions/{sid}/actions", json={"type": "accept"}
        ).status_code
        == 404
    )
    assert (
        other.client.get(
            f"{API}/stylist/turns/{turn}/events", params={"stream": "false"}
        ).status_code
        == 404
    )
    assert other.client.get(f"{API}/stylist/sessions").json() == []
    stylist.work()
