"""Live OpenAI check -- skipped unless you opt in, because it costs money.

    MYLO_RUN_LIVE_AI=1 MYLO_OPENAI_API_KEY=sk-... \
    MYLO_LIVE_PHOTO=../../openai-garment-intelligence/data/input/formalwear_test.jpeg \
    uv run pytest tests/test_openai_live.py -s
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
