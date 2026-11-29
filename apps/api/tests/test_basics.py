"""Basic wardrobe: tick everyday garments instead of photographing them."""

from __future__ import annotations

from sqlalchemy.orm import Session

from api_helpers import API
from capture_helpers import FakeTextEmbedder
from mylo_api.assistant import tools
from mylo_api.wardrobe.basics import CATALOGUE


def colours_of(catalogue, key):
    return {c["key"]: c for c in next(b for b in catalogue if b["key"] == key)["colours"]}


def test_catalogue_uses_real_leaf_categories(api) -> None:
    me = api.sign_up_and_in()
    r = me.client.get(f"{API}/wardrobe/basics")
    assert r.status_code == 200, r.text
    cat = r.json()
    assert [b["key"] for b in cat] == [b.key for b in CATALOGUE]
    tee = next(b for b in cat if b["key"] == "crew-tee")
    assert tee["name"] == "Crew-neck T-shirt" and tee["group"] == "Tops" and tee["kind"] == "tshirt"
    assert tee["category_id"] == api.leaf_category_id(me.client, "T-shirts")
    assert not any(c["owned"] for b in cat for c in b["colours"])
    assert tee["colours"][0]["title"] == "White crew-neck T-shirt"
    boots = next(b for b in cat if b["key"] == "chelsea-boots")
    assert boots["colours"][0]["title"] == "Brown Chelsea boots"


def test_ticked_basics_join_the_wardrobe_once(api) -> None:
    me = api.sign_up_and_in()
    picks = [
        {"key": "crew-tee", "colour": "white"},
        {"key": "straight-jeans", "colour": "mid-blue"},
    ]
    r = me.client.post(f"{API}/wardrobe/basics", json={"picks": picks})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["skipped"] == 0
    titles = sorted(i["title"] for i in body["added"])
    assert titles == ["Mid blue straight-leg jeans", "White crew-neck T-shirt"]
    tee = next(i for i in body["added"] if i["title"].startswith("White"))
    assert tee["source"] == "MANUAL"
    assert tee["colour_families"] == ["white"]
    assert tee["attributes"]["basic_kind"] == "tshirt"
    assert tee["attributes"]["user"]["pattern"] == {"value": "solid"}

    # Already owned (and a repeat in the same request) are skipped, not duplicated.
    again = picks + [{"key": "crew-tee", "colour": "black"}, {"key": "crew-tee", "colour": "black"}]
    r = me.client.post(f"{API}/wardrobe/basics", json={"picks": again})
    assert r.status_code == 201
    assert [i["title"] for i in r.json()["added"]] == ["Black crew-neck T-shirt"]
    assert r.json()["skipped"] == 3

    cat = me.client.get(f"{API}/wardrobe/basics").json()
    owned = colours_of(cat, "crew-tee")
    assert owned["white"]["owned"] and owned["black"]["owned"] and not owned["navy"]["owned"]
    assert len(me.client.get(f"{API}/wardrobe/items").json()["items"]) == 3


def test_unknown_basics_are_rejected(api) -> None:
    me = api.sign_up_and_in()
    for pick in ({"key": "crew-tee", "colour": "purple"}, {"key": "spacesuit", "colour": "white"}):
        r = me.client.post(f"{API}/wardrobe/basics", json={"picks": [pick]})
        assert r.status_code == 422, r.text
    assert me.client.get(f"{API}/wardrobe/items").json()["items"] == []
    r = me.client.post(f"{API}/wardrobe/basics", json={"picks": []})
    assert r.status_code == 422


def test_owned_is_per_user(api) -> None:
    alice, bob = api.sign_up_and_in(), api.sign_up_and_in()
    alice.client.post(
        f"{API}/wardrobe/basics", json={"picks": [{"key": "hoodie", "colour": "grey"}]}
    )
    cat = bob.client.get(f"{API}/wardrobe/basics").json()
    assert not colours_of(cat, "hoodie")["grey"]["owned"]
    r = bob.client.post(
        f"{API}/wardrobe/basics", json={"picks": [{"key": "hoodie", "colour": "grey"}]}
    )
    assert len(r.json()["added"]) == 1


def test_mylo_finds_basics_by_colour(api, test_db_engine) -> None:
    me = api.sign_up_and_in()
    picks = [{"key": "crew-tee", "colour": c} for c in ("black", "grey", "white")]
    me.client.post(f"{API}/wardrobe/basics", json={"picks": picks})
    with Session(bind=test_db_engine) as db:
        ctx = tools.ToolContext(db=db, user_id=me.user_id, text_embedder=FakeTextEmbedder())
        out = tools.find_garments(ctx, category="T-shirts", colour="black")
    assert out["total"] == 1
    assert [g["title"] for g in out["garments"]] == ["Black crew-neck T-shirt"]


def test_every_catalogue_colour_has_a_family() -> None:
    from mylo_api.assistant.colours import families_from_name

    for basic in CATALOGUE:
        for colour in basic.colours:
            assert families_from_name(colour.name), f"{basic.key}:{colour.key}"


def test_men_women_and_unisex_basics(api) -> None:
    me = api.sign_up_and_in()
    cat = me.client.get(f"{API}/wardrobe/basics").json()
    fits = {b["key"]: b["fit"] for b in cat}
    assert set(fits.values()) == {"men", "women", "unisex"}
    assert (
        fits["crew-tee"] == "unisex" and fits["chinos"] == "men" and fits["slip-dress"] == "women"
    )
    groups = [b["group"] for b in cat]
    assert "Dresses and jumpsuits" in groups and "Accessories" in groups
    r = me.client.post(
        f"{API}/wardrobe/basics", json={"picks": [{"key": "midi-skirt", "colour": "camel"}]}
    )
    skirt = r.json()["added"][0]
    assert skirt["title"] == "Camel midi skirt"
    assert skirt["category_id"] == api.leaf_category_id(me.client, "Skirts")
    assert skirt["colour_families"] == ["beige"]
