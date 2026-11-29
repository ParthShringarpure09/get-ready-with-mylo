"""Phase 3b: clean product images for confirmed garments (fake generator, no network)."""

from __future__ import annotations

import pytest
from sqlalchemy import text

from api_helpers import API
from capture_helpers import FakeAnalyzer, FakeGenerator, make_photo
from mylo_api.config import get_settings
from mylo_api.intelligence import fidelity
from mylo_api.intelligence.reconstruction import build_prompt, effective_value


def consenting(api):
    me = api.sign_up_and_in()
    me.client.patch(f"{API}/me/profile", json={"settings": {"ai_processing_consent": True}})
    return me


def analysed(api, run_worker, seed=0):
    """Signed-in user with one analysed photo; returns (me, captures by name)."""
    me = consenting(api)
    me.client.post(f"{API}/uploads", files={"file": ("a.jpg", make_photo(seed), "image/jpeg")})
    run_worker(FakeAnalyzer(), max_jobs=1)
    caps = {c["garment"]["name"]: c for c in me.client.get(f"{API}/captures").json()}
    return me, caps


def item(me, item_id):
    return me.client.get(f"{API}/wardrobe/items/{item_id}").json()


def test_confirm_queues_and_worker_renders_product_image(api, storage, run_worker) -> None:
    me, caps = analysed(api, run_worker)
    jacket = caps["Navy pinstripe suit jacket"]
    created = me.client.post(f"{API}/captures/{jacket['id']}/confirm", json={}).json()
    assert created["attributes"]["reconstruction"]["status"] == "QUEUED"

    gen = FakeGenerator(colour=(30, 36, 51))  # same navy as the observed #1e2433
    assert run_worker(generator=gen) >= 1 and gen.calls == 1

    rec = item(me, created["id"])["attributes"]["reconstruction"]
    assert rec["status"] == "COMPLETED" and rec["is_generated"] is True
    assert rec["model"] == "fake-image-model"
    # The synthetic photo is almost all navy, the hardest case for a
    # grey-world light estimate; real photos carry more neutral context.
    assert rec["fidelity"]["status"] == "pass" and rec["fidelity"]["delta_e"] < 6
    assert rec["fidelity"]["reference"] == "photo_pixels"

    img = me.client.get(
        f"{API}/wardrobe/items/{created['id']}/image", params={"variant": "generated"}
    )
    assert img.status_code == 200 and img.headers["content-type"] == "image/png"
    assert img.headers["x-mylo-image-kind"] == "generated"
    photo = me.client.get(f"{API}/wardrobe/items/{created['id']}/image")
    assert photo.headers["x-mylo-image-kind"] == "photo"


def test_prompt_uses_only_observed_facts_and_user_corrections(api, storage, run_worker) -> None:
    me, caps = analysed(api, run_worker)
    jacket = caps["Navy pinstripe suit jacket"]
    me.client.post(
        f"{API}/captures/{jacket['id']}/confirm",
        json={"corrections": {"buttons": {"value": "two dark buttons"}}},
    )
    gen = FakeGenerator()
    run_worker(generator=gen)
    prompt = gen.prompts[0]
    assert "lapel: notch" in prompt  # observed
    assert "buttons: two dark buttons" in prompt  # user correction wins
    assert "tailored" not in prompt  # fit was only inferred
    assert "champagne tie" in prompt  # told to remove the occluding item


def test_colour_drift_is_flagged_for_review(api, storage, run_worker) -> None:
    me, caps = analysed(api, run_worker)
    created = me.client.post(
        f"{API}/captures/{caps['Navy pinstripe suit jacket']['id']}/confirm", json={}
    ).json()
    run_worker(generator=FakeGenerator(colour=(95, 100, 112)))  # lighter, greyer: the real failure
    fid = item(me, created["id"])["attributes"]["reconstruction"]["fidelity"]
    assert fid["status"] == "review"
    assert fid["lightness_shift"] > 15


def test_mostly_hidden_garment_is_not_rendered(api, storage, run_worker) -> None:
    me, caps = analysed(api, run_worker)
    created = me.client.post(
        f"{API}/captures/{caps['Navy pinstripe waistcoat']['id']}/confirm", json={}
    ).json()
    assert created["attributes"]["reconstruction"] == {
        "status": "NOT_QUEUED",
        "reason": "needs_better_photo",
    }
    gen = FakeGenerator()
    run_worker(generator=gen)
    assert gen.calls == 0


def test_failed_generation_retries_then_marks_item(api, storage, run_worker, test_db_engine):
    me, caps = analysed(api, run_worker)
    created = me.client.post(
        f"{API}/captures/{caps['Champagne silk tie']['id']}/confirm", json={}
    ).json()
    broken = FakeGenerator(fail=True)
    for _ in range(3):
        with test_db_engine.begin() as conn:
            conn.execute(
                text("UPDATE app.processing_jobs SET run_after = now() WHERE status='QUEUED'")
            )
        run_worker(generator=broken)
    rec = item(me, created["id"])["attributes"]["reconstruction"]
    assert rec["status"] == "FAILED" and "RateLimitError" in rec["error"]
    r = me.client.get(
        f"{API}/wardrobe/items/{created['id']}/image", params={"variant": "generated"}
    )
    assert r.status_code == 404

    # The user can ask again; it succeeds once the provider recovers.
    r = me.client.post(f"{API}/wardrobe/items/{created['id']}/reconstruct")
    assert r.status_code == 202
    run_worker()
    assert item(me, created["id"])["attributes"]["reconstruction"]["status"] == "COMPLETED"


def test_reconstruct_endpoint_rules(api, storage, run_worker, monkeypatch) -> None:
    me, caps = analysed(api, run_worker)
    created = me.client.post(
        f"{API}/captures/{caps['Champagne silk tie']['id']}/confirm", json={}
    ).json()
    url = f"{API}/wardrobe/items/{created['id']}/reconstruct"
    assert me.client.post(url).status_code == 409  # already queued from confirm
    run_worker()
    assert me.client.post(url).status_code == 202  # regenerate

    manual = me.client.post(
        f"{API}/wardrobe/items",
        json={"category_id": api.leaf_category_id(me.client), "title": "Typed-in tie"},
    ).json()
    r = me.client.post(f"{API}/wardrobe/items/{manual['id']}/reconstruct")
    assert r.status_code == 422 and r.json()["error"]["code"] == "no_source_photo"

    run_worker()
    monkeypatch.setattr(get_settings(), "reconstructions_per_user_per_day", 2)
    assert me.client.post(url).status_code == 429


def test_deleted_item_job_is_skipped_and_files_cleaned(api, storage, run_worker) -> None:
    me, caps = analysed(api, run_worker)
    created = me.client.post(
        f"{API}/captures/{caps['Champagne silk tie']['id']}/confirm", json={}
    ).json()
    assert me.client.delete(f"{API}/wardrobe/items/{created['id']}").status_code == 204
    gen = FakeGenerator()
    assert run_worker(generator=gen) >= 1 and gen.calls == 0  # skipped, not failed


def test_retry_after_crash_does_not_duplicate_assets(api, storage, run_worker, test_db_engine):
    me, caps = analysed(api, run_worker)
    created = me.client.post(
        f"{API}/captures/{caps['Champagne silk tie']['id']}/confirm", json={}
    ).json()
    run_worker()
    with test_db_engine.begin() as conn:  # pretend the job must run again
        conn.execute(
            text(
                "UPDATE app.processing_jobs SET status='QUEUED', run_after=now() "
                "WHERE kind='GARMENT_RECONSTRUCTION' AND user_id=:u"
            ),
            {"u": me.user_id},
        )
    run_worker()
    with test_db_engine.connect() as conn:
        n = conn.execute(
            text(
                "SELECT count(*) FROM app.garment_assets WHERE wardrobe_item_id=:i "
                "AND asset_type='PROCESSED'"
            ),
            {"i": created["id"]},
        ).scalar_one()
    assert n == 1


def test_other_users_cannot_reconstruct_or_view(api, storage, run_worker) -> None:
    me, caps = analysed(api, run_worker)
    created = me.client.post(
        f"{API}/captures/{caps['Champagne silk tie']['id']}/confirm", json={}
    ).json()
    run_worker()
    other = api.sign_up_and_in()
    base = f"{API}/wardrobe/items/{created['id']}"
    assert other.client.post(f"{base}/reconstruct").status_code == 404
    assert other.client.get(f"{base}/image", params={"variant": "generated"}).status_code == 404


# --- unit tests ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("lab1", "lab2", "expected"),
    [  # Sharma, Wu & Dalal (2005) CIEDE2000 test data
        ((50, 2.6772, -79.7751), (50, 0, -82.7485), 2.0425),
        ((50, 0, 0), (50, -1, 2), 2.3669),
        ((50, 2.5, 0), (73, 25, -18), 27.1492),
        ((60.2574, -34.0099, 36.2677), (60.4626, -34.1751, 39.4387), 1.2644),
        ((50, 2.5, 0), (50, 0, -2.5), 4.3065),
    ],
)
def test_ciede2000_reference_values(lab1, lab2, expected) -> None:
    assert fidelity.delta_e_2000(lab1, lab2) == pytest.approx(expected, abs=1e-4)


def test_effective_value_precedence() -> None:
    ai = {
        "lapel": {"value": "notch", "basis": "observed"},
        "fit": {"value": "slim", "basis": "inferred"},
    }
    assert effective_value("lapel", ai, {}) == "notch"
    assert effective_value("fit", ai, {}) is None  # inferred is not a fact
    assert effective_value("lapel", ai, {"lapel": {"value": "peak"}}) == "peak"


def test_prompt_presentation_by_category() -> None:
    assert "ghost mannequin" in build_prompt("Jacket", "Suit jackets and blazers", {}, {})
    assert "laid flat" in build_prompt("Tie", "Ties", {}, {})


def test_openai_image_generator_request_shape_and_decoding() -> None:
    """Exercises OpenAIImageGenerator with a stubbed client (no network)."""
    import base64
    from types import SimpleNamespace

    from mylo_api.intelligence.reconstruction import OpenAIImageGenerator, ReconstructionError

    calls = []

    def fake_edit(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(
            data=[SimpleNamespace(b64_json=base64.b64encode(b"PNGDATA").decode())]
        )

    gen = OpenAIImageGenerator("sk-test", "gpt-image-2", "1024x1536", "high")
    gen._client = SimpleNamespace(images=SimpleNamespace(edit=fake_edit))
    out = gen.generate(make_photo(), make_photo(1), "prompt text")
    assert out.image == b"PNGDATA" and out.model == "gpt-image-2"
    sent = calls[0]
    assert [name for name, _, _ in sent["image"]] == ["photo.jpg", "garment.jpg"]
    assert sent["output_format"] == "png" and sent["input_fidelity"] == "high"

    gen._client = SimpleNamespace(images=SimpleNamespace(edit=lambda **_: SimpleNamespace(data=[])))
    with pytest.raises(ReconstructionError, match="no image"):
        gen.generate(make_photo(), make_photo(1), "p")


def test_openai_analyzer_request_shape() -> None:
    from types import SimpleNamespace

    from capture_helpers import FORMALWEAR
    from mylo_api.intelligence.analyzer import AnalysisError, OpenAIGarmentAnalyzer

    calls = []

    def fake_parse(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(
            output_parsed=FORMALWEAR,
            model="gpt-x",
            usage=SimpleNamespace(input_tokens=1, output_tokens=2),
        )

    an = OpenAIGarmentAnalyzer("sk-test", "gpt-x")
    an._client = SimpleNamespace(responses=SimpleNamespace(parse=fake_parse))
    out = an.analyse(make_photo())
    assert out.model == "gpt-x" and out.usage == {"input_tokens": 1, "output_tokens": 2}
    sent = calls[0]
    assert sent["store"] is False
    assert sent["input"][0]["content"][1]["image_url"].startswith("data:image/jpeg;base64,")

    an._client = SimpleNamespace(
        responses=SimpleNamespace(parse=lambda **_: SimpleNamespace(output_parsed=None))
    )
    with pytest.raises(AnalysisError, match="no parsable"):
        an.analyse(make_photo())


def test_white_balance_removes_a_warm_colour_cast() -> None:
    """A navy garment photographed under warm light: raw pixels look brownish
    grey; after the light is estimated and removed, the garment is navy again."""
    import io

    import numpy as np
    from PIL import Image

    true_navy = (30, 40, 80)
    scene = Image.new("RGB", (400, 400), (235, 235, 235))  # neutral wall / bedding
    scene.paste(true_navy, (100, 80, 300, 360))
    scene.paste((120, 120, 120), (0, 300, 100, 400))  # something grey
    lin = fidelity._to_linear(np.asarray(scene))
    warm = fidelity._to_srgb255(lin * np.array([1.0, 0.82, 0.60])).astype("uint8")  # tungsten-ish
    buf = io.BytesIO()
    Image.fromarray(warm).save(buf, format="JPEG", quality=95)
    photo = buf.getvalue()
    crop_buf = io.BytesIO()
    Image.fromarray(warm[80:360, 100:300]).save(crop_buf, format="JPEG", quality=95)
    crop = crop_buf.getvalue()

    target = fidelity.hex_to_lab("#1e2850")
    raw, _ = fidelity.photo_garment_lab(crop, None)
    balanced, _ = fidelity.photo_garment_lab(
        crop, None, illuminant=fidelity.estimate_illuminant(photo)
    )
    assert fidelity.delta_e_2000(balanced, target) < fidelity.delta_e_2000(raw, target) / 2
    assert fidelity.delta_e_2000(balanced, target) < 8


def test_garment_cluster_is_chosen_by_hint_not_by_size() -> None:
    """A tie crop mostly showing the navy jacket behind it: the hint picks the
    tie's cluster even though the jacket has more pixels."""
    import io

    from PIL import Image

    img = Image.new("RGB", (200, 400), (30, 36, 51))  # jacket fills most of the box
    img.paste((232, 217, 196), (80, 0, 130, 400))  # the tie strip
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=95)
    lab, share = fidelity.photo_garment_lab(buf.getvalue(), fidelity.hex_to_lab("#e0d0b8"))
    assert fidelity.delta_e_2000(lab, fidelity.hex_to_lab("#e8d9c4")) < 3
    assert share < 0.4
