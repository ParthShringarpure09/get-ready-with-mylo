"""Unit tests: image handling, storage keys, analysis schema. No network."""

from __future__ import annotations

import io

import pytest
from PIL import Image
from sqlalchemy import text

from capture_helpers import FORMALWEAR, make_photo
from mylo_api.intelligence.schemas import GarmentAnalysis, LeafCategory
from mylo_api.media import images
from mylo_api.media.storage import LocalFileStorage


def test_schema_is_accepted_by_openai_strict_mode() -> None:
    from openai.lib._pydantic import to_strict_json_schema

    schema = to_strict_json_schema(GarmentAnalysis)
    assert schema["additionalProperties"] is False


def test_leaf_categories_match_the_database(test_db_engine) -> None:
    with test_db_engine.connect() as conn:
        leaves = set(
            conn.execute(
                text(
                    "SELECT c.name FROM app.categories c WHERE c.taxonomy_version = 'v1' "
                    "AND c.name NOT LIKE 'cat-%' AND NOT EXISTS "
                    "(SELECT 1 FROM app.categories k WHERE k.parent_id = c.id)"
                )
            ).scalars()
        )
    assert leaves == set(LeafCategory.__args__)


def test_range_validation_flags_bad_boxes_and_formality() -> None:
    bad = FORMALWEAR.model_copy(deep=True)
    bad.garments[0].bbox.x = -0.2
    bad.garments[1].formality.level = 9
    problems = bad.validate_ranges()
    assert any("bbox" in p for p in problems) and any("formality" in p for p in problems)
    assert FORMALWEAR.model_copy(deep=True).validate_ranges() == []


def test_unknown_basis_values_are_normalised_to_null() -> None:
    a = FORMALWEAR.model_copy(deep=True)
    a.garments[0].buttons.basis = "unknown"
    a.garments[0].buttons.value = "two"  # contradiction: unknown but has a value
    a.validate_ranges()
    assert a.garments[0].buttons.value is None


def test_normalise_fixes_orientation_and_returns_jpeg() -> None:
    exif = Image.Exif()
    exif[0x0112] = 6  # rotate 90 degrees on display
    raw = make_photo(size=(400, 200), exif=exif.tobytes())
    out = images.normalise_upload(raw, max_bytes=10**7, max_pixels=10**7)
    assert (out.width, out.height) == (200, 400)
    assert out.data[:2] == b"\xff\xd8" and len(out.checksum) == 64


def test_decompression_bomb_rejected() -> None:
    raw = make_photo(size=(3000, 3000))
    with pytest.raises(images.InvalidImage, match="too many pixels"):
        images.normalise_upload(raw, max_bytes=10**8, max_pixels=1_000_000)


def test_crop_and_degenerate_box_fallback() -> None:
    raw = make_photo(size=(1000, 1000))
    crop, w, h = images.crop_normalised(raw, 0.1, 0.1, 0.2, 0.3)
    assert (w, h) == (280, 380)  # box + 4% padding each side
    _, fw, fh = images.crop_normalised(raw, 0.5, 0.5, 0.0, 0.0)
    assert (fw, fh) == (1000, 1000)


def test_downscale_caps_longest_side() -> None:
    small = images.downscale_jpeg(make_photo(size=(4000, 3000)), 2048)
    with Image.open(io.BytesIO(small)) as img:
        assert max(img.size) == 2048


@pytest.mark.parametrize("key", ["../etc/passwd", "/abs/path.jpg", "users/../../x", "UPPER/x.jpg"])
def test_storage_rejects_unsafe_keys(tmp_path, key) -> None:
    store = LocalFileStorage(tmp_path)
    with pytest.raises(ValueError):
        store.put(key, b"x")


def test_storage_round_trip(tmp_path) -> None:
    store = LocalFileStorage(tmp_path)
    store.put("users/u1/uploads/a.jpg", b"data")
    assert store.get("users/u1/uploads/a.jpg") == b"data"
    store.delete("users/u1/uploads/a.jpg")
    with pytest.raises(FileNotFoundError):
        store.get("users/u1/uploads/a.jpg")
