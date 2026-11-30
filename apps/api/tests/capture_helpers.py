"""Fixtures for the photo-capture pipeline: temp storage, a fake analyzer
(no network, no OpenAI key), synthetic photos and a one-shot worker run."""

from __future__ import annotations

import io
from collections.abc import Iterator

import pytest
from PIL import Image
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from mylo_api.intelligence.analyzer import AnalysisError, AnalysisOutcome
from mylo_api.intelligence.embeddings import EmbedderInfo, EmbeddingError, l2_normalise
from mylo_api.intelligence.providers import Providers
from mylo_api.intelligence.reconstruction import GenerationOutcome, ReconstructionError
from mylo_api.intelligence.schemas import GarmentAnalysis
from mylo_api.main import app
from mylo_api.media.storage import LocalFileStorage, get_storage
from mylo_api.worker import run_once


def _attr(value, basis="observed"):
    return {"value": value, "basis": basis if value is not None else "unknown"}


def _garment(name, category, bbox, visibility="full", **extra):
    g = {
        "name": name,
        "short_name": extra.pop("short_name", name),
        "category": category,
        "is_accessory": category == "Ties",
        "is_main_subject": True,
        "bbox": dict(zip("xywh", bbox, strict=True)),
        "visibility": visibility,
        "cut_off_by_frame": False,
        "occluded_by": [],
        "primary_colour": {"name": "navy", "hex": "#1e2433", "basis": "observed"},
        "secondary_colours": [],
        "pattern": _attr("white pinstripe"),
        "fabric_appearance": _attr("smooth worsted look"),
        "lapel": _attr(None),
        "collar": _attr(None),
        "neckline": _attr(None),
        "sleeve_length": _attr(None),
        "heel_height": _attr(None),
        "closure": _attr(None),
        "buttons": _attr(None),
        "pockets": _attr(None),
        "fit": _attr("tailored", "inferred"),
        "details": [],
        "formality": {"level": 4, "basis": "inferred"},
        "occasions": ["office"],
        "seasons": ["autumn", "winter"],
        "descriptions": {
            "short": name,
            "visual": f"{name}, as seen.",
            "construction": "Buttons not visible.",
            "styling": "Business wear.",
        },
    }
    g.update(extra)
    return g


FORMALWEAR = GarmentAnalysis.model_validate(
    {
        "garments": [
            _garment(
                "Navy pinstripe suit jacket",
                "Suit jackets and blazers",
                (0.05, 0.05, 0.85, 0.9),
                lapel=_attr("notch"),
                occluded_by=["champagne tie"],
            ),
            _garment(
                "Navy pinstripe waistcoat",
                "Waistcoats",
                (0.3, 0.1, 0.3, 0.3),
                visibility="minimal",
                occluded_by=["suit jacket"],
            ),
            _garment(
                "Champagne silk tie",
                "Ties",
                (0.25, 0.0, 0.25, 0.8),
                primary_colour={"name": "champagne", "hex": "#e8d9c4", "basis": "observed"},
            ),
        ],
        "image_notes": "Indoor light; garments on a hanger.",
    }
)


class FakeAnalyzer:
    def __init__(self, analysis: GarmentAnalysis = FORMALWEAR, fail: bool = False) -> None:
        self.analysis, self.fail, self.calls = analysis, fail, 0

    def analyse(self, jpeg: bytes) -> AnalysisOutcome:
        self.calls += 1
        assert jpeg[:2] == b"\xff\xd8", "analyzer must receive a JPEG"
        if self.fail:
            raise AnalysisError("OpenAI request failed: APITimeoutError")
        return AnalysisOutcome(
            analysis=self.analysis.model_copy(deep=True),
            model="fake-vision-model",
            usage={"input_tokens": 1000, "output_tokens": 500},
        )


class FakeGenerator:
    """Returns a product-style PNG: a garment-coloured block on white."""

    def __init__(self, colour=(30, 36, 51), fail: bool = False) -> None:
        self.colour, self.fail, self.calls, self.prompts = colour, fail, 0, []

    def generate(self, photo: bytes, crop: bytes, prompt: str) -> GenerationOutcome:
        self.calls += 1
        self.prompts.append(prompt)
        assert photo[:2] == b"\xff\xd8" and crop[:2] == b"\xff\xd8"
        if self.fail:
            raise ReconstructionError("OpenAI image request failed: RateLimitError")
        img = Image.new("RGB", (512, 768), (255, 255, 255))
        img.paste(self.colour, (96, 64, 416, 704))
        out = io.BytesIO()
        img.save(out, format="PNG")
        return GenerationOutcome(image=out.getvalue(), model="fake-image-model", prompt=prompt)


class FakeTextEmbedder:
    """Hashed bag-of-words: cosine similarity tracks word overlap, so ranking
    tests are meaningful without calling OpenAI."""

    info = EmbedderInfo("fake-text-embedder", "v1", 64)

    def __init__(self, fail: bool = False) -> None:
        self.fail, self.calls = fail, 0

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        import hashlib
        import re

        self.calls += 1
        if self.fail:
            raise EmbeddingError("OpenAI embedding request failed: APIConnectionError")
        out = []
        for t in texts:
            v = [0.0] * 64
            for w in re.findall(r"[a-z0-9]+", t.lower()):
                v[int(hashlib.md5(w.encode()).hexdigest(), 16) % 64] += 1.0
            out.append(l2_normalise(v))
        return out


class FakeImageEmbedder:
    """Mean colour + coarse colour histogram: similar colours -> similar vectors."""

    info = EmbedderInfo("fake-image-embedder", "v1", 30)

    def __init__(self) -> None:
        self.calls = 0

    def embed_image(self, image: bytes) -> list[float]:
        self.calls += 1
        with Image.open(io.BytesIO(image)) as img:
            small = img.convert("RGB").resize((32, 32))
        raw = small.tobytes()
        px = [tuple(raw[i : i + 3]) for i in range(0, len(raw), 3)]
        hist = [0.0] * 27
        for r, g, b in px:
            hist[(r // 86) * 9 + (g // 86) * 3 + b // 86] += 1
        mean = [sum(c[i] for c in px) / len(px) / 255 for i in range(3)]
        return l2_normalise(hist + [m * len(px) for m in mean])


def make_photo(seed: int = 0, size=(600, 800), fmt="JPEG", exif: bytes | None = None) -> bytes:
    img = Image.new("RGB", size, (30, 36, 51))
    for i in range(0, size[0], 20):  # pinstripes; seed shifts them so checksums differ
        img.paste((220, 220, 220), (i + seed % 20, 0, i + seed % 20 + 2, size[1]))
    img.paste((232, 217, 196), (160, 0, 300, 640))  # a "tie"
    out = io.BytesIO()
    kwargs = {"exif": exif} if exif else {}
    img.save(out, format=fmt, **kwargs)
    return out.getvalue()


@pytest.fixture
def storage(tmp_path) -> Iterator[LocalFileStorage]:
    store = LocalFileStorage(tmp_path / "storage")
    app.dependency_overrides[get_storage] = lambda: store
    try:
        yield store
    finally:
        app.dependency_overrides.pop(get_storage, None)


@pytest.fixture
def run_worker(test_db_engine: Engine, storage):
    """Call to process queued jobs synchronously, as the worker would."""

    def _run(
        analyzer=None, max_jobs: int = 10, generator=None, text_embedder=None, image_embedder=None
    ) -> int:
        providers = Providers(
            analyzer or FakeAnalyzer(),
            generator or FakeGenerator(),
            text_embedder or FakeTextEmbedder(),
            image_embedder or FakeImageEmbedder(),
        )
        processed = 0
        for _ in range(max_jobs):
            with Session(bind=test_db_engine, expire_on_commit=False) as db:
                if not run_once(db, providers, storage, "pytest-worker"):
                    break
            processed += 1
        return processed

    return _run
