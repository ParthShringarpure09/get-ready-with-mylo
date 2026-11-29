"""Add garments from a receipt photo: read (one paid call, nothing stored), then add."""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from api_helpers import API
from capture_helpers import make_photo
from mylo_api.main import app
from mylo_api.receipts.model import ReceiptLine, ReceiptOutcome, ReceiptReading
from mylo_api.receipts.routes import receipt_reader_dep
from mylo_api.receipts.service import receipt_limiter


def line(name, category, colour=None, hex_=None, **kw):
    return ReceiptLine(
        name=name, category=category, colour_name=colour, colour_hex=hex_,
        size=kw.get("size"), quantity=kw.get("quantity", 1), price=kw.get("price"),
        currency=kw.get("currency"),
    )  # fmt: skip


class FakeReader:
    def __init__(self, reading: ReceiptReading):
        self.reading, self.calls = reading, 0

    def read(self, jpeg: bytes) -> ReceiptOutcome:
        self.calls += 1
        assert jpeg[:2] == b"\xff\xd8"  # a re-encoded JPEG, never the raw upload
        return ReceiptOutcome(reading=self.reading, model="fake-receipt-model")


ZARA = ReceiptReading(
    is_receipt=True,
    store="Zara",
    purchase_date="2026-11-12",
    lines=[
        line("Slim fit stretch jeans", "Jeans", "black", "#1c1c1e", size="32", price=29.99,
             currency="gbp"),
        line("Ribbed tank top", "T-shirts", "white", "not-a-hex", size="M", price=9.99,
             currency="GBP"),
        line("Wool scarf", "Scarves", None, None),
    ],
)  # fmt: skip


@pytest.fixture
def reader():
    receipt_limiter.reset()
    fake = FakeReader(ZARA)
    app.dependency_overrides[receipt_reader_dep] = lambda: fake
    yield fake
    app.dependency_overrides.pop(receipt_reader_dep, None)


def consenting(api):
    me = api.sign_up_and_in()
    me.client.patch(f"{API}/me/profile", json={"settings": {"ai_processing_consent": True}})
    return me


def read(me, data: bytes | None = None):
    photo = make_photo() if data is None else data
    return me.client.post(f"{API}/receipts/read", files={"file": ("r.jpg", photo, "image/jpeg")})


def test_reading_needs_consent(api, reader) -> None:
    me = api.sign_up_and_in()
    r = read(me)
    assert r.status_code == 403 and r.json()["error"]["code"] == "consent_required"
    assert reader.calls == 0


def test_reading_lists_lines_and_stores_nothing(api, reader, test_db_engine) -> None:
    me = consenting(api)
    with Session(test_db_engine) as db:
        uploads_before = db.scalar(text("SELECT count(*) FROM app.media_uploads"))
    r = read(me)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["store"] == "Zara" and body["purchase_date"] == "2026-11-12"
    jeans, tank, scarf = body["lines"]
    assert jeans["category_id"] == api.leaf_category_id(me.client, "Jeans")
    assert jeans["colour_hex"] == "#1c1c1e" and jeans["currency"] == "GBP"
    assert tank["colour_hex"] is None and tank["colour_name"] == "white"  # bad hex dropped
    assert scarf["colour_name"] is None
    with Session(test_db_engine) as db:
        assert db.scalar(text("SELECT count(*) FROM app.media_uploads")) == uploads_before
        ops = db.scalars(
            text("SELECT operation FROM app.ai_usage_events WHERE user_id = :u"), {"u": me.user_id}
        ).all()
    assert ops == ["RECEIPT_READING"]
    # Reading adds nothing by itself.
    assert me.client.get(f"{API}/wardrobe/items").json()["items"] == []


def test_not_a_receipt(api, reader) -> None:
    reader.reading = ReceiptReading(is_receipt=False, store=None, purchase_date=None, lines=[])
    r = read(consenting(api))
    assert r.status_code == 422 and r.json()["error"]["code"] == "not_a_receipt"


def test_non_images_are_rejected_before_any_call(api, reader) -> None:
    r = read(consenting(api), b"%PDF-1.7 not an image")
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_image"
    assert reader.calls == 0


def test_ticked_lines_join_the_wardrobe(api, reader) -> None:
    me = consenting(api)
    body = read(me).json()
    picks = [
        {k: v for k, v in ln.items() if k not in ("category", "quantity")}
        for ln in body["lines"][:2]
    ]
    r = me.client.post(
        f"{API}/receipts/add",
        json={"store": body["store"], "purchase_date": body["purchase_date"], "lines": picks},
    )
    assert r.status_code == 201, r.text
    jeans, tank = r.json()["added"]
    assert jeans["title"] == "Slim fit stretch jeans" and jeans["source"] == "MANUAL"
    assert jeans["colour_families"] == ["black"]
    assert jeans["attributes"]["art_kind"] == "jeans"
    assert jeans["attributes"]["purchase"] == {
        "store": "Zara", "date": "2026-11-12", "size": "32", "price": 29.99, "currency": "GBP",
    }  # fmt: skip
    assert jeans["attributes"]["provenance"]["source"] == "receipt"
    assert tank["colour_families"] == ["white"]  # from the name, no hex needed
    assert len(me.client.get(f"{API}/wardrobe/items").json()["items"]) == 2


def test_add_rejects_unknown_categories_and_bad_values(api) -> None:
    me = consenting(api)
    parent = next(
        c for c in me.client.get(f"{API}/categories").json() if c["parent_id"] is None
    )  # a parent category is not a leaf
    for bad in (
        {"name": "Thing", "category_id": parent["id"]},
        {"name": "Thing", "category_id": parent["id"], "colour_hex": "red"},
        {"name": "", "category_id": parent["id"]},
    ):
        r = me.client.post(f"{API}/receipts/add", json={"lines": [bad]})
        assert r.status_code == 422, bad
    assert me.client.get(f"{API}/wardrobe/items").json()["items"] == []


def test_reading_has_no_place_for_personal_details() -> None:
    fields = set(ReceiptReading.model_fields) | set(ReceiptLine.model_fields)
    for word in ("address", "card", "account", "order", "email", "phone", "customer"):
        assert not any(word in f for f in fields), word
