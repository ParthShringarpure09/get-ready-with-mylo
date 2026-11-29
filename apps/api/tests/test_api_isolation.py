"""Cross-user isolation and authentication coverage for every protected route.

The route list is read from the app's OpenAPI schema, so a new endpoint is
covered automatically: it must reject unauthenticated callers unless it is
explicitly listed in PUBLIC_ROUTES.
"""

from __future__ import annotations

import re

import pytest

from api_helpers import API, new_client
from mylo_api.main import app

PUBLIC_ROUTES = {
    ("POST", f"{API}/auth/register"),
    ("POST", f"{API}/auth/login"),
}
FAKE_ID = "00000000-0000-0000-0000-000000000001"


def _protected_routes() -> list[tuple[str, str]]:
    routes = []
    for path, methods in app.openapi()["paths"].items():
        if not path.startswith(API):
            continue
        for method in methods:
            route = (method.upper(), path)
            if route not in PUBLIC_ROUTES:
                routes.append(route)
    return sorted(routes)


def test_protected_route_list_is_not_empty() -> None:
    routes = _protected_routes()
    assert ("GET", f"{API}/wardrobe/items/{{item_id}}") in routes
    assert ("GET", f"{API}/auth/me") in routes


@pytest.mark.parametrize(("method", "path"), _protected_routes())
def test_unauthenticated_requests_are_rejected(api, method: str, path: str) -> None:
    url = re.sub(r"\{[a-z_]+\}", FAKE_ID, path)
    r = new_client().request(method, url, json={})
    assert r.status_code == 401, f"{method} {path} -> {r.status_code}"
    assert r.json()["error"]["code"] == "unauthenticated"


@pytest.fixture
def two_users(api):
    a, b = api.sign_up_and_in(), api.sign_up_and_in()
    tie = api.leaf_category_id(a.client)
    a_item = a.client.post(
        f"{API}/wardrobe/items", json={"category_id": tie, "title": "A's navy blazer"}
    ).json()
    b_item = b.client.post(
        f"{API}/wardrobe/items", json={"category_id": tie, "title": "B's grey coat"}
    ).json()
    return a, b, a_item, b_item


def test_each_user_sees_only_their_own_items(two_users) -> None:
    a, b, a_item, b_item = two_users
    a_ids = [i["id"] for i in a.client.get(f"{API}/wardrobe/items").json()["items"]]
    b_ids = [i["id"] for i in b.client.get(f"{API}/wardrobe/items").json()["items"]]
    assert a_ids == [a_item["id"]]
    assert b_ids == [b_item["id"]]
    assert a.client.get(f"{API}/wardrobe/items/{a_item['id']}").status_code == 200
    assert b.client.get(f"{API}/wardrobe/items/{b_item['id']}").status_code == 200


def test_user_b_cannot_read_update_or_delete_user_a_item(two_users) -> None:
    a, b, a_item, _ = two_users
    url = f"{API}/wardrobe/items/{a_item['id']}"

    for r in (
        b.client.get(url),
        b.client.patch(url, json={"title": "stolen"}),
        b.client.delete(url),
    ):
        # 404, not 403: B can't even learn that the id exists.
        assert r.status_code == 404
        assert r.json()["error"]["code"] == "not_found"

    unchanged = a.client.get(url).json()
    assert unchanged["title"] == "A's navy blazer"


def test_missing_and_foreign_items_are_indistinguishable(two_users) -> None:
    a, b, a_item, _ = two_users
    foreign = b.client.get(f"{API}/wardrobe/items/{a_item['id']}")
    missing = b.client.get(f"{API}/wardrobe/items/{FAKE_ID}")
    assert foreign.status_code == missing.status_code == 404
    assert foreign.json() == missing.json()


def test_logout_of_one_user_does_not_affect_the_other(two_users) -> None:
    a, b, _, _ = two_users
    assert a.client.post(f"{API}/auth/logout").status_code == 204
    assert a.client.get(f"{API}/auth/me").status_code == 401
    assert b.client.get(f"{API}/auth/me").status_code == 200


def test_profiles_are_separate(two_users) -> None:
    a, b, _, _ = two_users
    a.client.patch(f"{API}/me/profile", json={"settings": {"units": "metric"}})
    assert b.client.get(f"{API}/me/profile").json()["settings"] == {}


def test_photo_capture_data_is_private(api, storage, run_worker) -> None:
    a, b = api.sign_up_and_in(), api.sign_up_and_in()
    a.client.patch(f"{API}/me/profile", json={"settings": {"ai_processing_consent": True}})
    from capture_helpers import make_photo

    body = a.client.post(
        f"{API}/uploads", files={"file": ("a.jpg", make_photo(seed=11), "image/jpeg")}
    ).json()
    run_worker()
    capture = a.client.get(f"{API}/captures").json()[0]

    assert b.client.get(f"{API}/captures").json() == []
    for r in (
        b.client.get(f"{API}/jobs/{body['job_id']}"),
        b.client.get(f"{API}/uploads/{body['upload_id']}/image"),
        b.client.get(f"{API}/captures/{capture['id']}"),
        b.client.get(f"{API}/captures/{capture['id']}/image"),
        b.client.post(f"{API}/captures/{capture['id']}/confirm", json={}),
        b.client.post(f"{API}/captures/{capture['id']}/reject"),
    ):
        assert r.status_code == 404, r.request.url
    # A's capture is untouched by B's attempts.
    assert a.client.get(f"{API}/captures/{capture['id']}").json()["review_status"] == "PENDING"

    item = a.client.post(f"{API}/captures/{capture['id']}/confirm", json={}).json()
    assert b.client.get(f"{API}/wardrobe/items/{item['id']}/image").status_code == 404
