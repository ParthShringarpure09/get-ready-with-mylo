"""Mylo manages the wardrobe: seasons, verified updates, removal only after the
user confirms, and live status so a deleted garment never shows as added."""

from __future__ import annotations

from sqlalchemy.orm import Session

from api_helpers import API
from capture_helpers import FakeTextEmbedder
from mylo_api.assistant import tools
from test_assistant import add, ask, scripted  # noqa: F401 - registers the fixture
from test_capture_flow import consenting, upload


def ctx_for(test_db_engine, me) -> tools.ToolContext:
    return tools.ToolContext(
        db=Session(bind=test_db_engine), user_id=me.user_id, text_embedder=FakeTextEmbedder()
    )


# --- seasons ------------------------------------------------------------------


def test_find_garments_by_season(api, test_db_engine) -> None:
    me = api.sign_up_and_in()
    coat = add(api, me, "Wool coat", "Coats", "camel", None, seasons=["autumn", "winter"])
    add(api, me, "Linen shirt", "Shirts", "white", None, seasons=["summer"])
    tee = add(api, me, "Plain tee", "T-shirts", "white", None, seasons=["all year"])
    out = tools.find_garments(ctx_for(test_db_engine, me), season="winter")
    assert out["total"] == 2
    assert {g["id"] for g in out["garments"]} == {coat["id"], tee["id"]}


# --- updates are saved through the app's own service and read back -------------


def test_update_garment_saves_and_reports_the_stored_state(api, test_db_engine) -> None:
    me = api.sign_up_and_in()
    jacket = add(api, me, "Navy pinstripe blazer", "Suit jackets and blazers", "navy", "#1e2433")
    ctx = ctx_for(test_db_engine, me)
    out = tools.update_garment(ctx, jacket["id"], colour="dark blue", availability="IN_LAUNDRY")
    assert out["saved"] is True and ctx.changed is True
    assert out["garment"]["colour"] == "dark blue"
    assert out["garment"]["colour_families"] == ["blue"]
    assert out["garment"]["availability"] == "IN_LAUNDRY"
    # The database agrees (what the wardrobe screen will show).
    item = me.client.get(f"{API}/wardrobe/items/{jacket['id']}").json()
    assert item["attributes"]["user"]["primary_colour"]["name"] == "dark blue"
    assert item["colour_families"] == ["blue"] and item["availability_status"] == "IN_LAUNDRY"


def test_update_garment_refuses_what_it_cannot_do(api, test_db_engine) -> None:
    me, other = api.sign_up_and_in(), api.sign_up_and_in()
    mine = add(api, me, "Tee", "T-shirts", "white")
    theirs = add(api, other, "Their tee", "T-shirts", "black")
    ctx = ctx_for(test_db_engine, me)
    assert "error" in tools.update_garment(ctx, theirs["id"], title="Mine now")
    assert "error" in tools.update_garment(ctx, mine["id"], colour="glorbish")
    assert "error" in tools.update_garment(ctx, mine["id"], category="Tops")  # a group, not a leaf
    assert "error" in tools.update_garment(ctx, mine["id"])  # nothing to change
    assert ctx.changed is False
    assert other.client.get(f"{API}/wardrobe/items/{theirs['id']}").json()["title"] == "Their tee"


# --- removal needs the user's tap -------------------------------------------------


def test_removal_is_only_proposed(api, scripted, test_db_engine) -> None:  # noqa: F811
    me = api.sign_up_and_in()
    blazer = add(api, me, "Navy pinstripe blazer", "Suit jackets and blazers", "navy")
    scripted.calls = [("request_removal", {"garment_ids": [blazer["id"]]})]
    scripted.reply = "Tap Remove to take it out of your wardrobe."
    body = ask(me, "Remove the navy pinstripe blazer").json()
    assert [g["id"] for g in body["pending_removal"]] == [blazer["id"]]
    assert body["garments"] == []  # shown as a removal card, not as a normal card
    assert body["wardrobe_changed"] is False
    # Still there until the user confirms with the normal delete.
    assert me.client.get(f"{API}/wardrobe/items/{blazer['id']}").status_code == 200
    assert me.client.delete(f"{API}/wardrobe/items/{blazer['id']}").status_code == 204
    assert me.client.get(f"{API}/wardrobe/items/{blazer['id']}").status_code == 404


def test_removal_ignores_other_peoples_garments(api, scripted) -> None:  # noqa: F811
    me, other = api.sign_up_and_in(), api.sign_up_and_in()
    theirs = add(api, other, "Their coat", "Coats", "black")
    scripted.calls = [("request_removal", {"garment_ids": [theirs["id"]]})]
    assert ask(me, "remove it").json()["pending_removal"] == []


def test_chat_reports_changes_so_screens_refresh(api, scripted) -> None:  # noqa: F811
    me = api.sign_up_and_in()
    tee = add(api, me, "Tee", "T-shirts", "white")
    scripted.calls = [("update_garment", {"garment_id": tee["id"], "title": None,
                                          "colour": "black", "category": None,
                                          "availability": None})]  # fmt: skip
    scripted.extra_ids = [tee["id"]]  # the model refers to the garment it changed
    body = ask(me, "make it black").json()
    assert body["wardrobe_changed"] is True
    assert body["garments"][0]["colour_families"] == ["black"]


# --- live status: the database is the source of truth --------------------------


def test_deleted_garments_never_show_as_added(api, storage, run_worker) -> None:
    me = consenting(api)
    body = upload(me).json()
    run_worker()
    captures = me.client.get(f"{API}/captures", params={"upload_id": body["upload_id"]}).json()
    jacket = next(c for c in captures if c["garment"]["name"] == "Navy pinstripe suit jacket")
    assert jacket["in_wardrobe"] is None  # pending: not added yet
    item = me.client.post(f"{API}/captures/{jacket['id']}/confirm", json={}).json()

    again = me.client.get(f"{API}/captures/{jacket['id']}").json()
    assert again["review_status"] == "CONFIRMED" and again["in_wardrobe"] is True

    assert me.client.delete(f"{API}/wardrobe/items/{item['id']}").status_code == 204
    after = me.client.get(f"{API}/captures", params={"upload_id": body["upload_id"]}).json()
    gone = next(c for c in after if c["id"] == jacket["id"])
    assert gone["in_wardrobe"] is False  # the chat shows "Removed", never "Added"


def test_items_lookup_by_ids(api) -> None:
    me, other = api.sign_up_and_in(), api.sign_up_and_in()
    a = add(api, me, "Tee", "T-shirts", "white")
    b = add(api, me, "Jeans", "Jeans", "blue")
    theirs = add(api, other, "Their tee", "T-shirts", "black")
    me.client.delete(f"{API}/wardrobe/items/{b['id']}")
    ids = ",".join([a["id"], b["id"], theirs["id"], "nonsense"])
    found = me.client.get(f"{API}/wardrobe/items", params={"ids": ids}).json()["items"]
    assert [i["id"] for i in found] == [a["id"]]


def test_possible_duplicates_are_flagged(api, storage, run_worker) -> None:
    me = consenting(api)
    owned = add(api, me, "Navy pinstripe suit jacket", "Suit jackets and blazers", "navy",
                "#1e2433")  # fmt: skip
    body = upload(me).json()
    run_worker()
    captures = me.client.get(f"{API}/captures", params={"upload_id": body["upload_id"]}).json()
    by_name = {c["garment"]["name"]: c for c in captures}
    assert by_name["Navy pinstripe suit jacket"]["duplicate_of"] == {
        "id": owned["id"], "title": "Navy pinstripe suit jacket",
    }  # fmt: skip
    assert by_name["Champagne silk tie"]["duplicate_of"] is None


def test_confirm_uses_the_short_name(api, storage, run_worker) -> None:
    from capture_helpers import FORMALWEAR, FakeAnalyzer

    me = consenting(api)
    body = upload(me).json()
    analysis = FORMALWEAR.model_copy(deep=True)
    analysis.garments[0] = analysis.garments[0].model_copy(
        update={"name": "Navy pinstripe single-breasted suit jacket with notch lapels",
                "short_name": "Navy pinstripe blazer"}
    )  # fmt: skip
    run_worker(analyzer=FakeAnalyzer(analysis))
    captures = me.client.get(f"{API}/captures", params={"upload_id": body["upload_id"]}).json()
    jacket = next(c for c in captures if c["garment"]["short_name"] == "Navy pinstripe blazer")
    item = me.client.post(f"{API}/captures/{jacket['id']}/confirm", json={}).json()
    assert item["title"] == "Navy pinstripe blazer"


def test_new_colour_keeps_the_name_truthful(api, test_db_engine) -> None:
    me = api.sign_up_and_in()
    tie = add(api, me, "Champagne silk tie", "Ties", "champagne", "#e3d0b3")
    plain = add(api, me, "Silk scarf", "Scarves", "cream", "#eee6d3")
    ctx = ctx_for(test_db_engine, me)
    out = tools.update_garment(ctx, tie["id"], colour="dark blue")
    assert out["garment"]["title"] == "Dark blue silk tie"
    assert "picture_note" not in out  # added by hand: no photo to go stale
    out = tools.update_garment(ctx, plain["id"], colour="navy")
    assert out["garment"]["title"] == "Silk scarf"  # no colour word to swap
    # A name the user chose in the same change wins.
    out = tools.update_garment(ctx, tie["id"], colour="black", title="Wedding tie")
    assert out["garment"]["title"] == "Wedding tie"
