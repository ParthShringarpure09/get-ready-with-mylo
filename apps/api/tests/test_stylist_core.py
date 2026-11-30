"""Stylist foundations: the validator, style rules, saved outfits."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from api_helpers import API
from mylo_api.stylist import garments, outfits
from mylo_api.stylist.rules import StyleRules
from mylo_api.stylist.validate import Weather, validate
from stylist_helpers import DATE_WARDROBE, GIRLS_WARDROBE, fill

# --- the validator -----------------------------------------------------------


def owned_of(engine, user_id) -> dict[str, garments.Garment]:
    with Session(engine) as db:
        return {str(g.id): g for g in garments.wardrobe(db, user_id)}


@pytest.fixture
def date_wardrobe(api, test_db_engine):
    me = api.sign_up_and_in()
    ids = fill(me, DATE_WARDROBE)
    return me, ids, owned_of(test_db_engine, me.user_id)


def look(ids, **slots):
    out = []
    for slot, titles in slots.items():
        for t in [titles] if isinstance(titles, str) else titles:
            out.append({"slot": slot, "item_id": ids[t]})
    return out


def codes(result):
    return sorted({p.code for p in result.errors})


def test_a_good_outfit_passes(date_wardrobe) -> None:
    _, ids, owned = date_wardrobe
    outfit = look(
        ids,
        top="Cream cashmere jumper",
        bottom="Chocolate wool trousers",
        outer="Navy wool overcoat",
        shoes="Tan suede chelsea boots",
        accessory="Brown leather belt",
    )
    r = validate(outfit, owned, StyleRules(), Weather(feels_like_c=6, precip_probability=30))
    assert r.ok, r.errors


def test_garments_not_in_this_wardrobe_fail(api, date_wardrobe, test_db_engine) -> None:
    me, ids, owned = date_wardrobe
    other = api.sign_up_and_in()
    their = fill(other, DATE_WARDROBE[:1])
    outfit = look(ids, bottom="Chocolate wool trousers") + [
        {"slot": "top", "item_id": their["Cream cashmere jumper"]},  # another user's
    ]
    assert "not_owned" in codes(validate(outfit, owned, StyleRules()))
    made_up = look(ids, bottom="Dark indigo jeans") + [
        {"slot": "top", "item_id": str(uuid.uuid4())}
    ]
    assert "not_owned" in codes(validate(made_up, owned, StyleRules()))
    assert "not_owned" in codes(
        validate([{"slot": "top", "item_id": "item_102"}], owned, StyleRules())
    )


def test_structure_and_slots(date_wardrobe) -> None:
    _, ids, owned = date_wardrobe
    assert "structure" in codes(validate(look(ids, top="White oxford shirt"), owned, StyleRules()))
    assert "wrong_slot" in codes(
        validate(
            look(ids, top="Dark indigo jeans", bottom="Chocolate wool trousers"),
            owned,
            StyleRules(),
        )
    )
    twice = look(ids, top="White oxford shirt", bottom="Dark indigo jeans")
    twice.append(twice[0])
    assert "duplicate" in codes(validate(twice, owned, StyleRules()))
    two_tops = look(ids, top=["White oxford shirt", "Camel knit polo"], bottom="Dark indigo jeans")
    assert "structure" in codes(validate(two_tops, owned, StyleRules()))
    layered = look(
        ids, top=["White oxford shirt", "Cream cashmere jumper"], bottom="Dark indigo jeans"
    )
    assert validate(layered, owned, StyleRules()).ok


def test_availability_and_exclusions(api, date_wardrobe, test_db_engine) -> None:
    me, ids, _ = date_wardrobe
    me.client.patch(
        f"{API}/wardrobe/items/{ids['Dark indigo jeans']}",
        json={"availability_status": "IN_LAUNDRY"},
    )
    owned = owned_of(test_db_engine, me.user_id)
    outfit = look(ids, top="White oxford shirt", bottom="Dark indigo jeans")
    assert "unavailable" in codes(validate(outfit, owned, StyleRules()))
    assert validate(outfit, owned, StyleRules(), allow_unavailable={ids["Dark indigo jeans"]}).ok
    assert "excluded" in codes(
        validate(
            outfit,
            owned,
            StyleRules(),
            excluded={ids["White oxford shirt"]},
            allow_unavailable={ids["Dark indigo jeans"]},
        )
    )
    rules = StyleRules(excluded_items=[ids["White oxford shirt"]])
    assert "excluded" in codes(
        validate(outfit, owned, rules, allow_unavailable={ids["Dark indigo jeans"]})
    )


def test_weather(date_wardrobe) -> None:
    _, ids, owned = date_wardrobe
    no_coat = look(
        ids,
        top="Cream cashmere jumper",
        bottom="Chocolate wool trousers",
        shoes="Tan suede chelsea boots",
    )
    assert "weather_cold" in codes(validate(no_coat, owned, StyleRules(), Weather(feels_like_c=4)))
    assert validate(no_coat, owned, StyleRules(), Weather(feels_like_c=15)).ok
    coat = no_coat + look(ids, outer="Navy wool overcoat")
    assert "weather_hot" in codes(validate(coat, owned, StyleRules(), Weather(feels_like_c=27)))


def test_hard_rules_heels_arms_colours(api, test_db_engine) -> None:
    me = api.sign_up_and_in()
    ids = fill(me, GIRLS_WARDROBE)
    owned = owned_of(test_db_engine, me.user_id)
    rules = StyleRules(max_heel_cm=5, cover_arms=True)

    good = look(ids, top="Black long-sleeve bodysuit", bottom="Black leather-look trousers",
                shoes="Black block-heel ankle boots", bag="Silver crossbody bag")  # fmt: skip
    assert validate(good, owned, rules).ok

    stilettos = look(ids, top="Black long-sleeve bodysuit", bottom="Black leather-look trousers",
                     shoes="Black stiletto heels")  # fmt: skip
    assert "rule_heel" in codes(validate(stilettos, owned, rules))

    cami = look(
        ids,
        top="Plum satin camisole",
        bottom="Black midi skirt",
        shoes="Black block-heel ankle boots",
    )
    assert "rule_arms" in codes(validate(cami, owned, rules))
    cami_with_blazer = cami + look(ids, outer="Black cropped blazer")
    assert "rule_arms" in codes(validate(cami_with_blazer, owned, rules))  # strict: it may come off

    assert "rule_colour" in codes(
        validate(cami_with_blazer, owned, StyleRules(avoid_colours=["purple"]))
    )


# --- style rules -----------------------------------------------------------------


def test_style_rules_round_trip_with_history(api, test_db_engine) -> None:
    me = api.sign_up_and_in()
    assert me.client.get(f"{API}/stylist/profile").json()["max_heel_cm"] is None
    r = me.client.put(
        f"{API}/stylist/profile",
        json={
            "max_heel_cm": 5,
            "cover_arms": True,
            "avoid_colours": ["orange"],
            "style_notes": "Minimal",
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["max_heel_cm"] == 5 and r.json()["cover_arms"] is True
    me.client.put(f"{API}/stylist/profile", json={"max_heel_cm": 6, "cover_arms": True})
    got = me.client.get(f"{API}/stylist/profile").json()
    assert got["max_heel_cm"] == 6 and got["avoid_colours"] == [] and got["style_notes"] is None
    with Session(test_db_engine) as db:
        rows = db.execute(
            text(
                "SELECT value->>'value', effective_to IS NULL, provenance"
                " FROM app.preference_profiles"
                " WHERE user_id = :u AND preference_key = 'max_heel_cm' ORDER BY effective_from"
            ),
            {"u": me.user_id},
        ).all()
    assert [(r[0], r[1], r[2]) for r in rows] == [
        ("5.0", False, "USER_STATED"),
        ("6.0", True, "USER_STATED"),
    ]
    bad = me.client.put(f"{API}/stylist/profile", json={"avoid_colours": ["mauve-ish"]})
    assert bad.status_code == 422


# --- saved outfits ---------------------------------------------------------------


def make_outfit(test_db_engine, me, ids, titles) -> str:
    with Session(test_db_engine) as db:
        owned = {g.title: g for g in garments.wardrobe(db, me.user_id)}
        picks = [(owned[t].role, owned[t]) for t in titles]
        o = outfits.create(
            db,
            me.user_id,
            picks,
            {"occasion": "date at Wonderbar", "explanation": "Warm neutrals."},
        )
        db.commit()
        return str(o.id)


def test_saved_outfits_lifecycle(api, test_db_engine) -> None:
    me = api.sign_up_and_in()
    ids = fill(me, DATE_WARDROBE)
    oid = make_outfit(
        test_db_engine,
        me,
        ids,
        ["Cream cashmere jumper", "Chocolate wool trousers", "Navy wool overcoat"],
    )
    assert me.client.get(f"{API}/outfits").json() == []  # generated, not saved

    r = me.client.post(f"{API}/outfits/{oid}/save", json={})
    assert r.status_code == 200 and r.json()["name"] == "Date at Wonderbar"
    assert [s["slot"] for s in r.json()["slots"]] == ["outer", "top", "bottom"]
    r = me.client.patch(f"{API}/outfits/{oid}", json={"name": "Friday drinks"})
    assert r.json()["name"] == "Friday drinks"
    assert me.client.post(f"{API}/outfits/{oid}/worn").json()["last_worn_at"]

    # A garment deleted later is flagged, not dropped, and nothing breaks.
    me.client.delete(f"{API}/wardrobe/items/{ids['Navy wool overcoat']}")
    saved = me.client.get(f"{API}/outfits").json()
    assert len(saved) == 1 and saved[0]["missing"] == 1
    coat = next(s for s in saved[0]["slots"] if s["slot"] == "outer")
    assert coat["missing"] is True and coat["title"] == "Navy wool overcoat"

    with Session(test_db_engine) as db:
        events = (
            db.execute(
                text(
                    "SELECT event_type FROM app.feedback_events"
                    " WHERE outfit_id = :o ORDER BY timestamp"
                ),
                {"o": oid},
            )
            .scalars()
            .all()
        )
    assert events == ["SAVED", "WORN"]

    assert me.client.post(f"{API}/outfits/{oid}/unsave").status_code == 204
    assert me.client.get(f"{API}/outfits").json() == []
    assert me.client.delete(f"{API}/outfits/{oid}").status_code == 204
    assert me.client.get(f"{API}/outfits/{oid}").status_code == 404


def test_outfits_are_private(api, test_db_engine) -> None:
    me = api.sign_up_and_in()
    ids = fill(me, DATE_WARDROBE[:4])
    oid = make_outfit(test_db_engine, me, ids, ["White oxford shirt", "Chocolate wool trousers"])
    other = api.sign_up_and_in()
    for call in (
        lambda: other.client.get(f"{API}/outfits/{oid}"),
        lambda: other.client.post(f"{API}/outfits/{oid}/save", json={}),
        lambda: other.client.patch(f"{API}/outfits/{oid}", json={"name": "x"}),
        lambda: other.client.post(f"{API}/outfits/{oid}/worn"),
        lambda: other.client.delete(f"{API}/outfits/{oid}"),
    ):
        assert call().status_code == 404
