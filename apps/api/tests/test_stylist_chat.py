# ruff: noqa: E501 - long scenario assertions read better unwrapped
"""The Personal Stylist end to end: chat -> job -> agent (the rule-based
stand-in, driving the real tools) -> the server's review -> events -> looks.
"""

from __future__ import annotations

import re

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from api_helpers import API
from capture_helpers import FakeAnalyzer, FakeGenerator, FakeImageEmbedder, FakeTextEmbedder
from mylo_api.intelligence.providers import Providers
from mylo_api.stylist import chat
from mylo_api.stylist.pipeline import StylistProviders
from mylo_api.worker import run_once
from stylist_fakes import FakePlaces, FakeWeather, RuleStylistAgent
from stylist_helpers import DATE_WARDROBE, GIRLS_WARDROBE, add, fill

EMOJI = re.compile("[\U0001f300-\U0001faff✨]")


class Stylist:
    def __init__(self, engine, storage):
        self.engine, self.storage = engine, storage
        self.model = RuleStylistAgent()
        self.places = FakePlaces()
        self.weather = FakeWeather()
        self.embedder = None

    def work(self) -> int:
        providers = Providers(
            FakeAnalyzer(), FakeGenerator(), FakeTextEmbedder(), FakeImageEmbedder()
        )
        providers.stylist = StylistProviders(self.model, self.places, self.weather, self.embedder)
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


def lines(events) -> list[str]:
    return [e["data"]["line"] for e in events if e["type"] == "status" and e["data"]["line"]]


def slots(outfit) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for s in outfit["slots"]:
        out.setdefault(s["slot"], []).append(s["title"])
    return out


def hero(outfit) -> str:
    """The piece a look is built around: its (first) top, or the dress."""
    return next(s["item_id"] for s in outfit["slots"] if s["slot"] in ("top", "one_piece"))


def titles(outfits) -> set[str]:
    return {s["title"] for o in outfits for s in o["slots"]}


# --- the date at Wonderbar: dress first, ask after ----------------------------------


def test_date_at_wonderbar(api, stylist, test_db_engine) -> None:
    me = api.sign_up_and_in()
    fill(me, DATE_WARDROBE)
    sid = stylist.session(me)

    # No time given: the looks come anyway, and the one question comes after them.
    r = stylist.say(me, sid, "I've got a date at Wonderbar in Glasgow on Friday!")
    looks = r["last"]["outfits"]
    assert 1 <= len(looks) <= 3
    assert len({frozenset(s["item_id"] for s in o["slots"]) for o in looks}) == len(looks)
    assert len({hero(o) for o in looks}) == len(looks)  # different hero pieces
    assert r["last"]["content"].endswith("What time's the date?")
    assert r["last"]["payload"]["question"] is True
    assert r["last"]["payload"]["quick"] == ["Another look", "More casual", "Dressier"]
    assert stylist.weather.calls[-1].hour == 12  # no time: the midday forecast

    first = looks[0]
    s = slots(first)
    assert s["top"] == ["Cream cashmere jumper"]
    assert s["bottom"] == ["Chocolate wool trousers"]
    assert s["outer"] == ["Navy wool overcoat"]  # feels like 4°C: a coat on every look
    assert all(slots(o).get("outer") for o in looks)
    gap = next(g for g in first["gaps"] if g["used_title"])
    assert gap["wanted"] == "camel overcoat" and gap["used_title"] == "Navy wool overcoat"
    assert (
        "You don't have a camel overcoat, so I used your navy wool overcoat."
        in r["last"]["content"]
    )
    assert "Worth adding to your wardrobe: a camel overcoat." in r["last"]["content"]
    assert any("Offer your coat" in t for t in first["tips"])
    assert any("umbrella" in t.lower() for t in first["tips"])
    assert first["look_name"] == "The classic" and first["occasion"] == "Date at Wonderbar"

    # He worked with his tools, and the chat showed it while he did.
    used = [name for name, _ in stylist.model.tools]
    for tool in (
        "get_style_profile",
        "wardrobe_overview",
        "search_wardrobe",
        "get_weather",
        "check_outfit",
    ):
        assert tool in used
    assert {"researching", "searching", "tailoring", "reveal"} <= set(states(r["events"]))
    assert "Checking the Glasgow weather…" in lines(
        r["events"]
    ) or "Checking the Wonderbar weather…" in lines(r["events"])
    assert "Looking through your coats and jackets…" in lines(r["events"])
    assert r["events"][-1]["type"] == "done"

    # The answer: the forecast for 9pm, new looks, and no second question.
    r = stylist.say(me, sid, "9pm")
    assert stylist.weather.calls[-1].hour == 21
    assert r["last"]["outfits"] and not r["last"]["payload"].get("question")
    asked = [m for m in r["view"]["messages"] if (m["payload"] or {}).get("question")]
    assert len(asked) == 1

    # Where the weather came from is recorded with the looks.
    with Session(test_db_engine) as db:
        ctx = db.execute(
            text(
                "SELECT weather_source, location, occasion FROM app.contexts WHERE user_id = :u ORDER BY created_at DESC"
            ),
            {"u": me.user_id},
        ).first()
    assert (
        ctx[0] == "fake weather" and ctx[1]["name"] == "Wonderbar" and ctx[2] == "Date at Wonderbar"
    )


# --- girls' night: hard rules hold, and he says why ------------------------------------


def test_girls_night_keeps_the_rules(api, stylist) -> None:
    me = api.sign_up_and_in()
    fill(me, GIRLS_WARDROBE)
    me.client.put(f"{API}/stylist/profile", json={"max_heel_cm": 5, "cover_arms": True})
    sid = stylist.session(me)
    r = stylist.say(me, sid, "Girls' night in Merchant City on Saturday at 8pm")
    looks = r["last"]["outfits"]
    assert looks
    worn = titles(looks)
    assert "Plum satin camisole" not in worn and "Black stiletto heels" not in worn
    assert all(slots(o)["shoes"] == ["Black block-heel ankle boots"] for o in looks)  # 4 cm
    assert (
        "Plum satin camisole is bare-armed, and you like your arms covered, so I left it out."
        in r["last"]["content"]
    )
    assert any(slots(o).get("bag") == ["Silver crossbody bag"] for o in looks)


# --- small wardrobes: no made-up clothes ------------------------------------------------


def test_tiny_wardrobe_gets_gaps_not_made_up_clothes(api, stylist) -> None:
    me = api.sign_up_and_in()
    add(me, "White tee", "T-shirts", "white", "#ffffff", {})
    sid = stylist.session(me)
    r = stylist.say(me, sid, "Uni tomorrow at 10am in Glasgow")
    assert not r["last"].get("outfits")
    assert r["last"]["payload"]["link"]["href"] == "/wardrobe"
    assert "something for your legs" in r["last"]["content"]


def test_empty_wardrobe(api, stylist) -> None:
    me = api.sign_up_and_in()
    sid = stylist.session(me)
    r = stylist.say(me, sid, "Uni tomorrow at 10am")
    assert r["last"]["payload"]["link"]["href"] == "/wardrobe"
    with Session(stylist.engine) as db:
        n = db.execute(
            text("SELECT count(*) FROM app.outfits WHERE user_id = :u"), {"u": me.user_id}
        ).scalar()
    assert n == 0


def test_no_occasion_yet_asks_what_for(api, stylist) -> None:
    me = api.sign_up_and_in()
    fill(me, DATE_WARDROBE[:4])
    sid = stylist.session(me)
    r = stylist.say(me, sid, "hi!")
    assert not r["last"].get("outfits") and r["last"]["payload"]["question"] is True
    assert "link" not in r["last"]["payload"]  # the wardrobe is fine: just no occasion yet


def test_serious_occasion_has_no_jokes(api, stylist) -> None:
    me = api.sign_up_and_in()
    fill(me, DATE_WARDROBE)
    sid = stylist.session(me)
    r = stylist.say(me, sid, "I have a funeral on Thursday at 11am in Glasgow")
    assert r["last"]["outfits"]
    assert not EMOJI.search(r["last"]["content"]) and "Ooh" not in r["last"]["content"]
    assert stylist.model.answers[-1].tone == "serious"


def test_serious_tone_strips_emoji_even_if_the_model_adds_some(api, stylist) -> None:
    class Cheery(RuleStylistAgent):
        def _answer(self, *a):
            ans = super()._answer(*a)
            ans.message += " 🌹✨"
            return ans

    stylist.model = Cheery()
    me = api.sign_up_and_in()
    fill(me, DATE_WARDROBE)
    sid = stylist.session(me)
    r = stylist.say(me, sid, "Funeral on Thursday at 11am in Glasgow")
    assert not EMOJI.search(r["last"]["content"])


# --- follow-ups ----------------------------------------------------------------------------


def test_another_look_avoids_what_was_shown(api, stylist, test_db_engine) -> None:
    me = api.sign_up_and_in()
    fill(me, DATE_WARDROBE)
    sid = stylist.session(me)
    first = stylist.say(me, sid, "Date at Wonderbar in Glasgow tonight at 9pm")["last"]["outfits"]
    r = stylist.act(me, sid, "another_look")
    assert r["view"]["messages"][-2]["content"] == "Another look"
    second = r["last"]["outfits"]
    assert second and {o["id"] for o in second}.isdisjoint({o["id"] for o in first})
    assert frozenset(s["item_id"] for s in second[0]["slots"]) != frozenset(
        s["item_id"] for s in first[0]["slots"]
    )
    assert hero(second[0]) != hero(first[0])
    with Session(test_db_engine) as db:
        ev = (
            db.execute(
                text("SELECT event_type FROM app.feedback_events WHERE outfit_id = :o"),
                {"o": first[0]["id"]},
            )
            .scalars()
            .all()
        )
    assert ev == ["ANOTHER_LOOK"]

    # "Something different" counts as a dislike.
    stylist.act(me, sid, "reject")
    with Session(test_db_engine) as db:
        ev = (
            db.execute(
                text("SELECT event_type FROM app.feedback_events WHERE outfit_id = :o"),
                {"o": second[0]["id"]},
            )
            .scalars()
            .all()
        )
    assert ev == ["DISLIKED"]


def test_buttons_need_looks_first(api, stylist) -> None:
    me = api.sign_up_and_in()
    sid = stylist.session(me)
    r = me.client.post(f"{API}/stylist/sessions/{sid}/actions", json={"type": "another_look"})
    assert r.status_code == 409
    r = me.client.post(f"{API}/stylist/sessions/{sid}/actions", json={"type": "accept"})
    assert r.status_code == 422  # the old "Yes, build it" step is gone


def test_no_jeans_rules_them_out_for_the_chat(api, stylist) -> None:
    me = api.sign_up_and_in()
    ids = fill(me, DATE_WARDROBE)
    sid = stylist.session(me)
    r = stylist.say(me, sid, "Uni tomorrow at 10am in Glasgow, no jeans please")
    assert r["last"]["outfits"] and "Dark indigo jeans" not in titles(r["last"]["outfits"])
    view = me.client.get(f"{API}/stylist/sessions/{sid}").json()
    assert view["messages"][-1]["outfits"]
    # ...and a swap can't bring them back in this chat.
    oid = r["last"]["outfits"][0]["id"]
    opts = me.client.get(
        f"{API}/stylist/outfits/{oid}/swap-options", params={"slot": "bottom"}
    ).json()
    assert ids["Dark indigo jeans"] not in {o["id"] for o in opts}


def test_refresh_mid_conversation(api, stylist) -> None:
    me = api.sign_up_and_in()
    fill(me, DATE_WARDROBE)
    sid = stylist.session(me)
    r = me.client.post(
        f"{API}/stylist/sessions/{sid}/messages",
        json={"text": "Date at Wonderbar in Glasgow tonight at 9pm"},
    )
    turn = r.json()["turn_id"]
    # Refresh while the turn is queued: the chat is all there, and the turn too.
    view = me.client.get(f"{API}/stylist/sessions/{sid}").json()
    assert view["turn"]["id"] == turn and view["messages"][-1]["role"] == "user"
    busy = me.client.post(f"{API}/stylist/sessions/{sid}/messages", json={"text": "hello?"})
    assert busy.status_code == 409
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
    assert view["turn"] is None and view["messages"][-1]["outfits"][0]["slots"]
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
    looks = stylist.say(me, sid, "Date at Wonderbar in Glasgow tonight at 9pm")["last"]["outfits"]
    outfit = looks[0]
    opts = me.client.get(
        f"{API}/stylist/outfits/{outfit['id']}/swap-options", params={"slot": "top"}
    ).json()
    names = [o["title"] for o in opts]
    assert "Camel knit polo" in names and "Cream cashmere jumper" not in names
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
    # The swapped look replaces the old one among the looks Mylo knows are on screen.
    with Session(test_db_engine) as db:
        state = db.execute(
            text("SELECT state FROM app.styling_sessions WHERE id = :s"), {"s": sid}
        ).scalar()
    assert new["id"] in state["outfit_ids"] and outfit["id"] not in state["outfit_ids"]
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
                "SELECT preference_key, provenance FROM app.preference_profiles WHERE user_id = :u AND effective_to IS NULL"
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


def test_saved_outfit_is_suggested_alongside_new_looks(api, stylist) -> None:
    me = api.sign_up_and_in()
    fill(me, DATE_WARDROBE)
    sid = stylist.session(me)
    first = stylist.say(me, sid, "Date at Wonderbar in Glasgow tonight at 9pm")["last"]["outfits"][
        0
    ]
    saved = me.client.post(f"{API}/outfits/{first['id']}/save", json={}).json()
    assert saved["name"] == "The classic"  # the look's name is the default
    me.client.patch(f"{API}/outfits/{first['id']}", json={"name": "Friday drinks"})
    sid2 = stylist.session(me)
    r = stylist.say(me, sid2, "Another date tomorrow at 8pm at Wonderbar in Glasgow")
    assert r["last"]["payload"]["saved_hint"]["name"] == "Friday drinks"
    assert "Your 'Friday drinks' look would work here too." in r["last"]["content"]
    assert first["id"] not in {o["id"] for o in r["last"]["outfits"]}


def test_rule_stated_in_chat_applies_and_is_offered(api, stylist) -> None:
    me = api.sign_up_and_in()
    fill(me, GIRLS_WARDROBE)
    sid = stylist.session(me)
    r = stylist.say(
        me, sid, "Just so you know, I never wear heels over 5cm and I like my arms covered"
    )
    assert r["last"]["payload"]["rule_offer"] == {"max_heel_cm": 5.0, "cover_arms": True}
    assert not r["last"].get("outfits")
    assert (
        me.client.get(f"{API}/stylist/profile").json()["max_heel_cm"] is None
    )  # only if they say so
    # It holds for the rest of the chat.
    r = stylist.say(me, sid, "Night out tonight at 9pm in Merchant City")
    worn = titles(r["last"]["outfits"])
    assert worn and "Black stiletto heels" not in worn and "Plum satin camisole" not in worn


# --- the server has the last word ------------------------------------------------------------


def test_validation_is_final_even_if_the_model_misbehaves(api, stylist) -> None:
    stylist.model = RuleStylistAgent(
        misbehave=True
    )  # slips in a garment from nowhere, never fixes it
    me = api.sign_up_and_in()
    fill(me, DATE_WARDROBE)
    other = api.sign_up_and_in()
    fill(other, DATE_WARDROBE[:2])
    sid = stylist.session(me)
    r = stylist.say(me, sid, "Date at Wonderbar in Glasgow tonight at 9pm")
    # It was told what to fix...
    assert stylist.model.reviews[0] and "isn't in this wardrobe" in stylist.model.reviews[0]
    # ...and the broken look never reached the screen; the good ones did.
    looks = r["last"]["outfits"]
    sent = stylist.model.answers[-1].looks
    assert len(looks) == len(sent) - 1
    for o in looks:
        assert all(not s["missing"] for s in o["slots"])


def test_every_look_dropped_says_so_honestly(api, stylist) -> None:
    class AllBad(RuleStylistAgent):
        def _answer(self, *a):
            ans = super()._answer(*a)
            for lk in ans.looks:
                lk.item_ids = lk.item_ids[:1]  # a top alone: never a complete outfit
            return ans

    stylist.model = AllBad(misbehave=True)
    me = api.sign_up_and_in()
    fill(me, DATE_WARDROBE)
    sid = stylist.session(me)
    r = stylist.say(me, sid, "Date at Wonderbar in Glasgow tonight at 9pm")
    assert not r["last"]["outfits"] if "outfits" in r["last"] else True
    assert "couldn't make a look" in r["last"]["content"]


def test_search_with_embeddings_works(api, stylist) -> None:
    # Regression: the old pipeline called a method embedders don't have, so
    # every real styling turn crashed once an embedder was configured.
    stylist.embedder = FakeTextEmbedder()
    me = api.sign_up_and_in()
    fill(me, DATE_WARDROBE)
    sid = stylist.session(me)
    r = stylist.say(me, sid, "Date at Wonderbar in Glasgow tonight at 9pm")
    assert r["last"]["outfits"] and not r["last"]["payload"].get("error")
    assert stylist.embedder.calls > 0


def test_a_failed_turn_still_answers(api, stylist, test_db_engine) -> None:
    me = api.sign_up_and_in()
    fill(me, DATE_WARDROBE)
    stylist.model.fail = True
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
            f"{API}/stylist/sessions/{sid}/actions", json={"type": "another_look"}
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
