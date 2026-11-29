"""Photo capture end to end: upload -> job -> analysis -> review -> wardrobe.

Uses the fake analyzer; no network. The real OpenAI analyzer is exercised
only by tests/test_openai_live.py, which you run explicitly.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from api_helpers import API
from capture_helpers import FakeAnalyzer, make_photo
from mylo_api.config import get_settings
from mylo_api.intelligence.analyzer import PROMPT_VERSION
from mylo_api.jobs import queue


def consenting(api):
    me = api.sign_up_and_in()
    r = me.client.patch(f"{API}/me/profile", json={"settings": {"ai_processing_consent": True}})
    assert r.status_code == 200
    return me


def upload(me, photo: bytes | None = None, name="look.jpg", ctype="image/jpeg"):
    return me.client.post(
        f"{API}/uploads", files={"file": (name, make_photo() if photo is None else photo, ctype)}
    )


def test_upload_requires_consent(api, storage) -> None:
    me = api.sign_up_and_in()
    r = upload(me)
    assert r.status_code == 403 and r.json()["error"]["code"] == "consent_required"


def test_full_flow_from_photo_to_wardrobe(api, storage, run_worker) -> None:
    me = consenting(api)
    r = upload(me)
    assert r.status_code == 202, r.text
    body = r.json()
    assert body["job_status"] == "QUEUED" and body["duplicate"] is False

    job = me.client.get(f"{API}/jobs/{body['job_id']}").json()
    assert job["status"] == "QUEUED" and job["capture_record_ids"] == []

    assert run_worker() == 1
    job = me.client.get(f"{API}/jobs/{body['job_id']}").json()
    assert job["status"] == "COMPLETED" and job["attempts"] == 1
    assert len(job["capture_record_ids"]) == 3

    captures = me.client.get(f"{API}/captures", params={"upload_id": body["upload_id"]}).json()
    by_name = {c["garment"]["name"]: c for c in captures}
    assert set(by_name) == {
        "Navy pinstripe suit jacket",
        "Navy pinstripe waistcoat",
        "Champagne silk tie",
    }
    assert all(c["review_status"] == "PENDING" for c in captures)
    # The mostly hidden waistcoat is kept but flagged, not presented as complete.
    assert by_name["Navy pinstripe waistcoat"]["needs_better_photo"] is True
    assert by_name["Champagne silk tie"]["needs_better_photo"] is False
    tie = by_name["Champagne silk tie"]
    assert tie["provenance"]["model"] == "fake-vision-model"
    assert tie["provenance"]["prompt_version"] == PROMPT_VERSION

    crop = me.client.get(f"{API}/captures/{tie['id']}/image")
    assert crop.status_code == 200 and crop.headers["content-type"] == "image/jpeg"
    assert crop.headers["cache-control"].startswith("private")

    original = me.client.get(f"{API}/uploads/{body['upload_id']}/image")
    assert original.status_code == 200

    # Confirm with a user correction: stored apart from the AI output.
    r = me.client.post(
        f"{API}/captures/{tie['id']}/confirm",
        json={"corrections": {"primary_colour": {"name": "blush", "basis": "user"}}},
    )
    assert r.status_code == 201, r.text
    item = r.json()
    assert item["source"] == "PHOTO_CAPTURE"
    assert item["title"] == "Champagne silk tie"
    assert item["attributes"]["ai"]["primary_colour"]["name"] == "champagne"
    assert item["attributes"]["user"]["primary_colour"]["name"] == "blush"
    assert item["attributes"]["provenance"]["capture_record_id"] == tie["id"]

    ties = api.leaf_category_id(me.client, "Ties")
    assert item["category_id"] == ties
    assert me.client.get(f"{API}/wardrobe/items/{item['id']}/image").status_code == 200

    again = me.client.post(f"{API}/captures/{tie['id']}/confirm", json={})
    assert again.status_code == 409 and again.json()["error"]["code"] == "already_reviewed"

    waistcoat = by_name["Navy pinstripe waistcoat"]
    r = me.client.post(f"{API}/captures/{waistcoat['id']}/reject")
    assert r.status_code == 200 and r.json()["review_status"] == "REJECTED"
    pending = me.client.get(f"{API}/captures", params={"review_status": "PENDING"}).json()
    assert [c["garment"]["name"] for c in pending] == ["Navy pinstripe suit jacket"]


def test_confirm_with_user_chosen_category_and_title(api, storage, run_worker) -> None:
    me = consenting(api)
    upload(me)
    run_worker()
    jacket = next(
        c for c in me.client.get(f"{API}/captures").json() if c["garment"]["category"] != "Ties"
    )
    coats = api.leaf_category_id(me.client, "Coats")
    r = me.client.post(
        f"{API}/captures/{jacket['id']}/confirm", json={"category_id": coats, "title": "My coat"}
    )
    assert r.status_code == 201
    assert r.json()["category_id"] == coats and r.json()["title"] == "My coat"

    parent = api.parent_category_id(me.client)
    other = next(
        c for c in me.client.get(f"{API}/captures", params={"review_status": "PENDING"}).json()
    )
    r = me.client.post(f"{API}/captures/{other['id']}/confirm", json={"category_id": parent})
    assert r.status_code == 422


def test_same_photo_twice_is_not_reanalysed(api, storage, run_worker) -> None:
    me = consenting(api)
    photo = make_photo(seed=7)
    first, second = upload(me, photo).json(), upload(me, photo).json()
    assert second["duplicate"] is True
    assert second["job_id"] == first["job_id"]
    analyzer = FakeAnalyzer()
    run_worker(analyzer)
    assert analyzer.calls == 1


def test_original_is_stored_without_exif_or_gps(api, storage) -> None:
    from PIL import Image

    exif = Image.Exif()
    exif[0x010F] = "PhoneMaker"  # Make
    exif[0x8825] = {2: (55.0, 51.0, 0.0), 4: (4.0, 15.0, 0.0)}  # GPS block (Glasgow-ish)
    me = consenting(api)
    body = upload(me, make_photo(exif=exif.tobytes())).json()
    stored = me.client.get(f"{API}/uploads/{body['upload_id']}/image").content
    import io

    with Image.open(io.BytesIO(stored)) as img:
        assert dict(img.getexif()) == {}
        assert "exif" not in img.info


@pytest.mark.parametrize(
    ("payload", "name", "ctype", "code"),
    [
        (b"not an image at all", "x.jpg", "image/jpeg", "invalid_image"),
        (b"", "empty.jpg", "image/jpeg", "invalid_image"),
        (make_photo(fmt="GIF"), "anim.gif", "image/gif", "invalid_image"),
        (make_photo(fmt="PNG"), "ok.png", "image/png", None),  # PNG is accepted
    ],
)
def test_upload_validation_uses_content(api, storage, payload, name, ctype, code) -> None:
    me = consenting(api)
    r = upload(me, payload, name, ctype)
    if code is None:
        assert r.status_code == 202, r.text
    else:
        assert r.status_code == 422 and r.json()["error"]["code"] == code


def test_oversized_upload_rejected(api, storage, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "upload_max_bytes", 1000)
    me = consenting(api)
    r = upload(me)
    assert r.status_code == 413


def test_daily_quota(api, storage, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "uploads_per_user_per_day", 2)
    me = consenting(api)
    assert upload(me, make_photo(1)).status_code == 202
    assert upload(me, make_photo(2)).status_code == 202
    r = upload(me, make_photo(3))
    assert r.status_code == 429 and r.json()["error"]["code"] == "upload_quota_reached"


def test_failed_analysis_retries_then_fails_without_partial_results(
    api, storage, run_worker, test_db_engine
) -> None:
    me = consenting(api)
    body = upload(me).json()
    broken = FakeAnalyzer(fail=True)

    run_worker(broken)
    job = me.client.get(f"{API}/jobs/{body['job_id']}").json()
    assert job["status"] == "QUEUED" and job["attempts"] == 1
    assert "APITimeoutError" in job["last_error"]

    for _ in range(2):  # make the retry due now, then run it
        with test_db_engine.begin() as conn:
            conn.execute(
                text("UPDATE app.processing_jobs SET run_after = now() WHERE id = :id"),
                {"id": body["job_id"]},
            )
        run_worker(broken)

    job = me.client.get(f"{API}/jobs/{body['job_id']}").json()
    assert job["status"] == "FAILED" and job["attempts"] == 3
    assert me.client.get(f"{API}/captures").json() == []


def test_out_of_range_analysis_is_rejected(api, storage, run_worker) -> None:
    from capture_helpers import FORMALWEAR

    bad = FORMALWEAR.model_copy(deep=True)
    bad.garments[0].bbox.w = 3.0
    me = consenting(api)
    body = upload(me).json()
    run_worker(FakeAnalyzer(bad))
    job = me.client.get(f"{API}/jobs/{body['job_id']}").json()
    assert job["status"] == "QUEUED" and "bbox" in job["last_error"]


def test_stale_processing_job_is_reclaimed(api, storage, run_worker, test_db_engine) -> None:
    me = consenting(api)
    body = upload(me).json()
    with test_db_engine.begin() as conn:  # simulate a worker that crashed mid-job
        conn.execute(
            text(
                "UPDATE app.processing_jobs SET status='PROCESSING', attempts=1, "
                "locked_at = now() - interval '1 hour', locked_by='dead-worker' WHERE id = :id"
            ),
            {"id": body["job_id"]},
        )
    assert run_worker() == 1
    job = me.client.get(f"{API}/jobs/{body['job_id']}").json()
    assert job["status"] == "COMPLETED" and job["attempts"] == 2


def test_two_workers_never_claim_the_same_job(api, storage, test_db_engine) -> None:
    me = consenting(api)
    body = upload(me).json()
    holder = Session(bind=test_db_engine)
    try:
        holder.execute(
            text("SELECT id FROM app.processing_jobs WHERE id = :id FOR UPDATE"),
            {"id": body["job_id"]},
        )
        with Session(bind=test_db_engine) as other:
            claimed = queue.claim_next(other, "second-worker")
            assert claimed is None or str(claimed.id) != body["job_id"]
    finally:
        holder.rollback()
        holder.close()


def test_deleting_item_removes_its_image_file(api, storage, run_worker) -> None:
    me = consenting(api)
    upload(me)
    run_worker()
    capture = me.client.get(f"{API}/captures").json()[0]
    item = me.client.post(f"{API}/captures/{capture['id']}/confirm", json={}).json()
    key = (storage.root / f"users/{me.user_id}/crops").glob("*.jpg")
    before = len(list(key))
    assert me.client.delete(f"{API}/wardrobe/items/{item['id']}").status_code == 204
    after = len(list((storage.root / f"users/{me.user_id}/crops").glob("*.jpg")))
    assert after == before - 1


def test_job_rows_cascade_with_user(api, storage, test_db_engine) -> None:
    me = consenting(api)
    upload(me)
    with test_db_engine.begin() as conn:
        conn.execute(text("DELETE FROM app.users WHERE id = :id"), {"id": me.user_id})
        left = conn.execute(
            text("SELECT count(*) FROM app.processing_jobs WHERE user_id = :id"), {"id": me.user_id}
        ).scalar_one()
    assert left == 0


def test_backoff_schedule(api, storage, test_db_engine, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "job_retry_base_seconds", 30)
    me = consenting(api)
    body = upload(me).json()
    with Session(bind=test_db_engine, expire_on_commit=False) as db:
        job = queue.claim_next(db, "w")
        assert str(job.id) == body["job_id"]
        before = datetime.now(UTC)
        queue.mark_failed(db, job, "boom")
        assert job.run_after >= before + timedelta(seconds=29)


@pytest.mark.parametrize(
    ("visibility", "cut_off", "flagged"),
    [
        ("full", False, False),
        ("mostly", False, False),
        ("partial", False, False),
        ("minimal", False, True),
        ("full", True, False),  # cut off by the frame: still gets a product image
        ("partial", True, False),
    ],
)
def test_needs_better_photo_rule(api, storage, run_worker, visibility, cut_off, flagged) -> None:
    from capture_helpers import FORMALWEAR

    analysis = FORMALWEAR.model_copy(deep=True)
    analysis.garments = analysis.garments[:1]
    analysis.garments[0].visibility = visibility
    analysis.garments[0].cut_off_by_frame = cut_off
    me = consenting(api)
    upload(me)
    run_worker(FakeAnalyzer(analysis))
    [capture] = me.client.get(f"{API}/captures").json()
    assert capture["needs_better_photo"] is flagged


def test_iphone_heic_photo_is_accepted_and_stored_as_jpeg(api, storage) -> None:
    import io

    from PIL import Image

    exif = Image.Exif()
    exif[0x8825] = {2: (55.0, 51.0, 0.0), 4: (4.0, 15.0, 0.0)}  # GPS block
    img = Image.open(io.BytesIO(make_photo(seed=3, size=(300, 400))))
    buf = io.BytesIO()
    img.save(buf, format="HEIF", exif=exif.tobytes())
    me = consenting(api)
    r = upload(me, buf.getvalue(), "IMG_0001.HEIC", "image/heic")
    assert r.status_code == 202, r.text
    stored = me.client.get(f"{API}/uploads/{r.json()['upload_id']}/image").content
    with Image.open(io.BytesIO(stored)) as out:
        assert out.format == "JPEG" and out.size == (300, 400)
        assert dict(out.getexif()) == {}


def test_incidental_items_are_kept_apart_not_lost(api, storage, run_worker) -> None:
    """Items the model thinks are not the user's (the photographer's sandals at
    the edge of the frame) are flagged, not dropped: if the model is wrong, the
    user can still add them."""
    from capture_helpers import FORMALWEAR

    analysis = FORMALWEAR.model_copy(deep=True)
    analysis.garments[0].is_main_subject = False
    flagged = analysis.garments[0].name
    me = consenting(api)
    body = upload(me).json()
    run_worker(FakeAnalyzer(analysis))

    job = me.client.get(f"{API}/jobs/{body['job_id']}").json()
    assert len(job["capture_record_ids"]) == len(analysis.garments) - 1
    assert len(job["incidental_capture_ids"]) == 1
    assert job["notes"] == analysis.image_notes
    caps = {c["garment"]["name"]: c for c in me.client.get(f"{API}/captures").json()}
    assert caps[flagged]["incidental"] is True
    assert not any(c["incidental"] for n, c in caps.items() if n != flagged)
    r = me.client.post(f"{API}/captures/{caps[flagged]['id']}/confirm", json={})
    assert r.status_code == 201, r.text  # the user can overrule the model


def test_photo_with_nothing_found_is_analysed_again(api, storage, run_worker) -> None:
    from mylo_api.intelligence.schemas import GarmentAnalysis

    me = consenting(api)
    photo = make_photo(seed=11)
    first = upload(me, photo).json()
    run_worker(FakeAnalyzer(GarmentAnalysis(garments=[], image_notes="Nothing visible.")))
    assert me.client.get(f"{API}/jobs/{first['job_id']}").json()["capture_record_ids"] == []

    second = upload(me, photo).json()
    assert second["job_id"] != first["job_id"]  # a fresh analysis, same stored photo
    assert second["upload_id"] == first["upload_id"]
    analyzer = FakeAnalyzer()
    run_worker(analyzer)
    assert analyzer.calls == 1
    assert len(me.client.get(f"{API}/jobs/{second['job_id']}").json()["capture_record_ids"]) == 3
