"""Phase 3c/4: embeddings, hybrid search and the dev seed (fake embedders, no network)."""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from api_helpers import API
from capture_helpers import FakeAnalyzer, FakeGenerator, FakeTextEmbedder, make_photo
from mylo_api.config import get_settings
from mylo_api.main import app
from mylo_api.search.routes import text_embedder_dep


@pytest.fixture
def fake_query_embedder():
    embedder = FakeTextEmbedder()
    app.dependency_overrides[text_embedder_dep] = lambda: embedder
    try:
        yield embedder
    finally:
        app.dependency_overrides.pop(text_embedder_dep, None)


def add(me, api, title, category="Shirts", **attrs):
    r = me.client.post(
        f"{API}/wardrobe/items",
        json={
            "category_id": api.leaf_category_id(me.client, category),
            "title": title,
            "attributes": attrs,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def embeddings_of(engine, item_id):
    with engine.connect() as conn:
        return conn.execute(
            text(
                "SELECT modality, model_name, dimensions FROM app.embeddings "
                "WHERE wardrobe_item_id = :i ORDER BY modality"
            ),
            {"i": item_id},
        ).all()


def search(me, **body):
    r = me.client.post(f"{API}/search", json=body)
    assert r.status_code == 200, r.text
    return r.json()


# --- embeddings ---------------------------------------------------------------


def test_manual_item_gets_text_embedding(api, storage, run_worker, test_db_engine) -> None:
    me = api.sign_up_and_in()
    shirt = add(me, api, "White linen shirt", colour="white")
    assert run_worker() == 1
    assert embeddings_of(test_db_engine, shirt["id"]) == [("TEXT", "fake-text-embedder", 64)]


def test_unchanged_text_is_not_re_embedded(api, storage, run_worker) -> None:
    me = api.sign_up_and_in()
    shirt = add(me, api, "White linen shirt")
    embedder = FakeTextEmbedder()
    run_worker(text_embedder=embedder)
    me.client.patch(f"{API}/wardrobe/items/{shirt['id']}", json={"title": "White linen shirt"})
    run_worker(text_embedder=embedder)
    assert embedder.calls == 1  # same text, checksum unchanged
    me.client.patch(f"{API}/wardrobe/items/{shirt['id']}", json={"title": "Ivory linen shirt"})
    run_worker(text_embedder=embedder)
    assert embedder.calls == 2


def test_photo_garment_gets_text_and_image_embeddings(
    api, storage, run_worker, test_db_engine
) -> None:
    me = api.sign_up_and_in()
    me.client.patch(f"{API}/me/profile", json={"settings": {"ai_processing_consent": True}})
    me.client.post(f"{API}/uploads", files={"file": ("a.jpg", make_photo(5), "image/jpeg")})
    run_worker(FakeAnalyzer(), max_jobs=1)
    tie = next(
        c for c in me.client.get(f"{API}/captures").json() if c["garment"]["category"] == "Ties"
    )
    item = me.client.post(f"{API}/captures/{tie['id']}/confirm", json={}).json()
    run_worker(generator=FakeGenerator(colour=(232, 217, 196)))
    rows = embeddings_of(test_db_engine, item["id"])
    assert [r[0] for r in rows] == ["IMAGE", "TEXT"]
    with test_db_engine.connect() as conn:
        result = conn.execute(
            text(
                "SELECT result FROM app.processing_jobs WHERE kind='GARMENT_EMBEDDING' "
                "AND status='COMPLETED' AND payload->>'wardrobe_item_id' = :i "
                "ORDER BY finished_at DESC LIMIT 1"
            ),
            {"i": item["id"]},
        ).scalar_one()
    # The colour check passed, so the clean reconstruction was embedded.
    assert result["image"]["asset_type"] == "PROCESSED"


def test_embedding_failure_retries(api, storage, run_worker, test_db_engine) -> None:
    me = api.sign_up_and_in()
    shirt = add(me, api, "Blue shirt")
    run_worker(text_embedder=FakeTextEmbedder(fail=True))
    with test_db_engine.connect() as conn:
        status, err = conn.execute(
            text(
                "SELECT status, last_error FROM app.processing_jobs "
                "WHERE payload->>'wardrobe_item_id' = :i"
            ),
            {"i": shirt["id"]},
        ).one()
    assert status == "QUEUED" and "APIConnectionError" in err
    assert embeddings_of(test_db_engine, shirt["id"]) == []


def test_repeated_edits_queue_one_job(api, storage, test_db_engine) -> None:
    me = api.sign_up_and_in()
    shirt = add(me, api, "Blue shirt")
    for title in ("Navy shirt", "Dark navy shirt", "Midnight shirt"):
        me.client.patch(f"{API}/wardrobe/items/{shirt['id']}", json={"title": title})
    with test_db_engine.connect() as conn:
        n = conn.execute(
            text(
                "SELECT count(*) FROM app.processing_jobs WHERE status='QUEUED' "
                "AND payload->>'wardrobe_item_id' = :i"
            ),
            {"i": shirt["id"]},
        ).scalar_one()
    assert n == 1


# --- search -------------------------------------------------------------------


@pytest.fixture
def small_wardrobe(api, storage, run_worker):
    me = api.sign_up_and_in()
    items = {
        "suit": add(
            me,
            api,
            "Navy pinstripe suit jacket",
            "Suit jackets and blazers",
            user={
                "primary_colour": {"name": "navy"},
                "occasions": ["wedding", "office"],
                "formality": {"level": 5},
            },
        ),
        "tie": add(
            me,
            api,
            "Champagne silk tie",
            "Ties",
            user={"primary_colour": {"name": "champagne"}, "occasions": ["wedding"]},
        ),
        "hoodie": add(
            me,
            api,
            "Grey marl hoodie",
            "Sweatshirts and hoodies",
            user={"primary_colour": {"name": "grey"}, "occasions": ["gym"]},
        ),
        "jeans": add(
            me,
            api,
            "Indigo slim jeans",
            "Jeans",
            user={"primary_colour": {"name": "indigo"}, "occasions": ["weekend"]},
        ),
    }
    run_worker()
    return me, items


def test_search_ranks_by_meaning_and_words(small_wardrobe, fake_query_embedder) -> None:
    me, items = small_wardrobe
    out = search(me, query="navy jacket for a wedding")
    assert out["semantic_used"] is True
    ids = [r["item"]["id"] for r in out["results"]]
    assert ids[0] == items["suit"]["id"]
    assert items["hoodie"]["id"] not in ids[:2]
    top = out["results"][0]["signals"]
    assert "keyword" in top and "semantic" in top


def test_search_filters_are_hard_constraints(api, small_wardrobe, fake_query_embedder) -> None:
    me, items = small_wardrobe
    ties = api.leaf_category_id(me.client, "Ties")
    out = search(me, query="wedding", filters={"category_ids": [ties]})
    assert [r["item"]["id"] for r in out["results"]] == [items["tie"]["id"]]


def test_search_like_this_item(small_wardrobe, fake_query_embedder) -> None:
    me, items = small_wardrobe
    out = search(me, like_item_id=items["suit"]["id"])
    ids = [r["item"]["id"] for r in out["results"]]
    assert items["suit"]["id"] not in ids  # never returns the item itself
    assert all("similar" in r["signals"] for r in out["results"])


def test_search_without_embedder_degrades_to_keywords(small_wardrobe) -> None:
    me, items = small_wardrobe
    app.dependency_overrides[text_embedder_dep] = lambda: None
    try:
        out = search(me, query="hoodie")
    finally:
        app.dependency_overrides.pop(text_embedder_dep, None)
    assert out["semantic_used"] is False and out["notes"]
    assert [r["item"]["id"] for r in out["results"]] == [items["hoodie"]["id"]]


def test_search_validation(small_wardrobe, fake_query_embedder) -> None:
    me, _ = small_wardrobe
    r = me.client.post(f"{API}/search", json={})
    assert r.status_code == 422 and r.json()["error"]["code"] == "empty_query"


def test_search_never_crosses_users(api, small_wardrobe, fake_query_embedder) -> None:
    me, items = small_wardrobe
    other = api.sign_up_and_in()
    assert search(other, query="navy wedding jacket")["results"] == []
    r = other.client.post(f"{API}/search", json={"like_item_id": items["suit"]["id"]})
    assert r.status_code == 404


# --- seed ---------------------------------------------------------------------


@pytest.fixture
def seed_db(test_db_engine):
    db = Session(bind=test_db_engine, expire_on_commit=False)
    try:
        yield db
    finally:
        db.close()
        with test_db_engine.begin() as conn:
            conn.execute(text("DELETE FROM app.users WHERE email LIKE 'dev.%@example.com'"))


def _counts(engine):
    with engine.connect() as conn:
        return dict(
            conn.execute(
                text(
                    "SELECT u.email, count(w.id) FROM app.users u "
                    "LEFT JOIN app.wardrobe_items w ON w.user_id = u.id "
                    "WHERE u.email LIKE 'dev.%@example.com' GROUP BY u.email"
                )
            ).all()
        )


def test_seed_is_repeatable_and_separate(seed_db, test_db_engine) -> None:
    from mylo_api.seed import seed

    first = seed(seed_db, "a long dev password")
    assert first.users_created == 2 and first.items_created == 50
    second = seed(seed_db, "a long dev password")
    assert second.users_created == 0 and second.items_created == 0
    assert second.items_unchanged == 50
    assert _counts(test_db_engine) == {"dev.alex@example.com": 25, "dev.sam@example.com": 25}
    with test_db_engine.connect() as conn:
        queued = conn.execute(
            text(
                "SELECT count(*) FROM app.processing_jobs j JOIN app.users u ON u.id = j.user_id "
                "WHERE u.email LIKE 'dev.%@example.com' AND j.kind = 'GARMENT_EMBEDDING'"
            )
        ).scalar_one()
    assert queued == 50  # one per garment, not one per run


def test_seed_users_can_log_in_and_see_only_their_wardrobe(api, seed_db) -> None:
    from api_helpers import new_client
    from mylo_api.seed import seed

    seed(seed_db, "a long dev password")
    client = new_client()
    r = client.post(
        f"{API}/auth/login",
        json={"email": "dev.sam@example.com", "password": "a long dev password"},
    )
    assert r.status_code == 200
    titles = [
        i["title"]
        for i in client.get(f"{API}/wardrobe/items", params={"limit": 100}).json()["items"]
    ]
    assert len(titles) == 25 and "Emerald satin midi dress" in titles
    assert "Navy pinstripe suit jacket" not in titles  # that's Alex's


def test_seed_refuses_production_and_weak_passwords(seed_db, monkeypatch) -> None:
    from mylo_api.seed import seed

    with pytest.raises(SystemExit, match="12 characters"):
        seed(seed_db, "short")
    monkeypatch.setattr(get_settings(), "environment", "production")
    with pytest.raises(SystemExit, match="production"):
        seed(seed_db, "a long dev password")


def test_seed_categories_exist() -> None:
    from mylo_api.intelligence.schemas import LeafCategory
    from mylo_api.seed_data import USERS

    leaves = set(LeafCategory.__args__)
    assert all(row[2] in leaves for rows in USERS.values() for row in rows)
