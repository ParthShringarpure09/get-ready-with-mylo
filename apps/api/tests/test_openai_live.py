"""Live OpenAI check -- skipped unless you opt in, because it costs money.

    MYLO_RUN_LIVE_AI=1 MYLO_OPENAI_API_KEY=sk-... \
    MYLO_LIVE_PHOTO=../../openai-garment-intelligence/data/input/formalwear_test.jpeg \
    uv run pytest tests/test_openai_live.py -s

Add MYLO_RUN_LIVE_IMAGE=1 to also generate one product image (saved to
var/live_reconstruction.png, gitignored), and MYLO_RUN_LIVE_ML=1 (after
`uv sync --extra ml`) to run SigLIP 2 image embeddings locally.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from mylo_api.config import get_settings
from mylo_api.media import images

pytestmark = pytest.mark.skipif(
    os.environ.get("MYLO_RUN_LIVE_AI") != "1", reason="set MYLO_RUN_LIVE_AI=1 to call OpenAI"
)


def test_real_analysis_of_a_photo() -> None:
    from mylo_api.intelligence.analyzer import OpenAIGarmentAnalyzer

    settings = get_settings()
    assert settings.openai_api_key, "set MYLO_OPENAI_API_KEY"
    photo = Path(os.environ.get("MYLO_LIVE_PHOTO", "")).expanduser()
    assert photo.is_file(), "set MYLO_LIVE_PHOTO to a garment photo"

    raw = images.normalise_upload(photo.read_bytes(), max_bytes=10**8, max_pixels=10**8).data
    outcome = OpenAIGarmentAnalyzer(settings.openai_api_key, settings.openai_vision_model).analyse(
        images.downscale_jpeg(raw, settings.analysis_max_side)
    )
    assert outcome.analysis.validate_ranges() == []
    assert outcome.analysis.garments, "expected at least one garment"
    print(json.dumps({"model": outcome.model, "usage": outcome.usage}, indent=2))
    for g in outcome.analysis.garments:
        print(
            f"- {g.name} [{g.category}] visibility={g.visibility} "
            f"colour={g.primary_colour.name} buttons={g.buttons.value} ({g.buttons.basis})"
        )


@pytest.mark.skipif(
    os.environ.get("MYLO_RUN_LIVE_IMAGE") != "1",
    reason="set MYLO_RUN_LIVE_IMAGE=1 too: one analysis + one image generation (costs more)",
)
def test_real_reconstruction_of_first_clear_garment() -> None:
    """Analyse the photo, render the first clearly visible garment, save it to
    var/live_reconstruction.png and print the colour-fidelity report."""
    from mylo_api.intelligence import fidelity, reconstruction
    from mylo_api.intelligence.analyzer import OpenAIGarmentAnalyzer
    from mylo_api.jobs.garment_photo import LOW_VISIBILITY

    settings = get_settings()
    photo = Path(os.environ["MYLO_LIVE_PHOTO"]).expanduser()
    original = images.normalise_upload(photo.read_bytes(), max_bytes=10**8, max_pixels=10**8).data
    analysis = (
        OpenAIGarmentAnalyzer(settings.openai_api_key, settings.openai_vision_model)
        .analyse(images.downscale_jpeg(original, settings.analysis_max_side))
        .analysis
    )
    garment = next(
        g
        for g in analysis.garments
        if g.is_main_subject and g.visibility not in LOW_VISIBILITY and not g.cut_off_by_frame
    )
    b = garment.bbox
    crop, _, _ = images.crop_normalised(original, b.x, b.y, b.w, b.h)
    ai = garment.model_dump()
    prompt = reconstruction.build_prompt(garment.name, garment.category, ai, {})
    outcome = reconstruction.get_generator().generate(original, crop, prompt)

    out = Path("var/live_reconstruction.png")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(outcome.image)
    report = fidelity.colour_fidelity(
        outcome.image,
        crop,
        user_hex=None,
        observed_hex=reconstruction.observed_hex(ai),
        photo=original,
    )
    print(f"\nRendered: {garment.name} [{garment.category}] -> {out.resolve()}")
    print(json.dumps({"model": outcome.model, "fidelity": report.as_dict()}, indent=2))


def test_real_text_embedding() -> None:
    """Cheap: two short texts. Related garments should be closer than unrelated."""
    from mylo_api.intelligence.embeddings import OpenAITextEmbedder

    embedder = OpenAITextEmbedder(get_settings().openai_api_key)
    a, b, c = embedder.embed_texts(
        [
            "navy pinstripe suit jacket for a wedding",
            "dark blue formal blazer",
            "grey cotton gym hoodie",
        ]
    )
    cos = lambda x, y: sum(p * q for p, q in zip(x, y, strict=True))  # noqa: E731 (unit vectors)
    print(f"\nsuit~blazer={cos(a, b):.3f}  suit~hoodie={cos(a, c):.3f}  dims={len(a)}")
    assert len(a) == 1536 and cos(a, b) > cos(a, c)


@pytest.mark.skipif(
    os.environ.get("MYLO_RUN_LIVE_ML") != "1",
    reason="set MYLO_RUN_LIVE_ML=1 (needs `uv sync --extra ml`; downloads SigLIP 2 once)",
)
def test_real_siglip_image_embedding() -> None:
    from mylo_api.intelligence.embeddings import SiglipImageEmbedder

    photo = Path(os.environ["MYLO_LIVE_PHOTO"]).expanduser().read_bytes()
    vec = SiglipImageEmbedder().embed_image(photo)
    print(f"\nSigLIP 2 vector: {len(vec)} dims, norm={sum(v * v for v in vec) ** 0.5:.3f}")
    assert len(vec) == 768
