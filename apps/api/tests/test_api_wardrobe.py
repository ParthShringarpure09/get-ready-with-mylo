"""Wardrobe CRUD for a single signed-in user."""

from __future__ import annotations

from api_helpers import API


def _create(me, api, **overrides):
    body = {"category_id": api.leaf_category_id(me.client), "title": "Champagne silk tie"}
    body.update(overrides)
    return me.client.post(f"{API}/wardrobe/items", json=body)


def test_categories_v1_taxonomy_is_available(api) -> None:
    me = api.sign_up_and_in()
    cats = me.client.get(f"{API}/categories").json()
    v1 = [c for c in cats if c["taxonomy_version"] == "v1" and not c["name"].startswith("cat-")]
    assert len(v1) == 37  # 7 parents + 30 leaves (Tops and blouses, Heels added 30 Nov 2026)
    assert sum(1 for c in v1 if not c["is_leaf"]) == 7


def test_create_read_update_delete(api) -> None:
    me = api.sign_up_and_in()
    r = _create(me, api, attributes={"primary_colour": {"value": "champagne", "basis": "observed"}})
    assert r.status_code == 201, r.text
    item = r.json()
    assert item["source"] == "MANUAL"
    assert item["availability_status"] == "AVAILABLE"

    got = me.client.get(f"{API}/wardrobe/items/{item['id']}")
    assert got.status_code == 200 and got.json()["title"] == "Champagne silk tie"

    patched = me.client.patch(
        f"{API}/wardrobe/items/{item['id']}",
        json={"availability_status": "IN_LAUNDRY", "title": "Champagne tie"},
    )
    assert patched.status_code == 200
    assert patched.json()["availability_status"] == "IN_LAUNDRY"
    assert patched.json()["updated_at"] >= item["updated_at"]

    assert me.client.delete(f"{API}/wardrobe/items/{item['id']}").status_code == 204
    assert me.client.get(f"{API}/wardrobe/items/{item['id']}").status_code == 404


def test_client_cannot_set_owner_or_source(api) -> None:
    me = api.sign_up_and_in()
    other = api.sign_up_and_in()
    r = _create(me, api, user_id=str(other.user_id))
    assert r.status_code == 422
    r = _create(me, api, source="SEED")
    assert r.status_code == 422


def test_non_leaf_and_unknown_categories_are_rejected(api) -> None:
    me = api.sign_up_and_in()
    r = _create(me, api, category_id=api.parent_category_id(me.client))
    assert r.status_code == 422 and r.json()["error"]["code"] == "category_not_leaf"
    r = _create(me, api, category_id="00000000-0000-0000-0000-000000000000")
    assert r.status_code == 422 and r.json()["error"]["code"] == "unknown_category"


def test_invalid_availability_and_null_fields_rejected(api) -> None:
    me = api.sign_up_and_in()
    assert _create(me, api, availability_status="LOST").status_code == 422
    item = _create(me, api).json()
    r = me.client.patch(f"{API}/wardrobe/items/{item['id']}", json={"title": None})
    assert r.status_code == 422


def test_oversized_attributes_rejected(api) -> None:
    me = api.sign_up_and_in()
    assert _create(me, api, attributes={"blob": "x" * 40_000}).status_code == 422


def test_list_filters_and_cursor_pagination(api) -> None:
    me = api.sign_up_and_in()
    ids = [_create(me, api, title=f"Tie {i}").json()["id"] for i in range(5)]
    shirt = api.leaf_category_id(me.client, "Shirts")
    shirt_id = _create(me, api, category_id=shirt, title="White shirt").json()["id"]

    seen, cursor = [], None
    while True:
        params = {"limit": 2} | ({"cursor": cursor} if cursor else {})
        page = me.client.get(f"{API}/wardrobe/items", params=params).json()
        seen += [i["id"] for i in page["items"]]
        cursor = page["next_cursor"]
        if not cursor:
            break
    assert sorted(seen) == sorted([*ids, shirt_id]) and len(seen) == len(set(seen))

    only_shirts = me.client.get(f"{API}/wardrobe/items", params={"category_id": shirt}).json()
    assert [i["id"] for i in only_shirts["items"]] == [shirt_id]

    bad = me.client.get(f"{API}/wardrobe/items", params={"cursor": "garbage"})
    assert bad.status_code == 422
