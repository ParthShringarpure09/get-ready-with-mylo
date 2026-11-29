"""Embedding provider boundary.

Approved models (29 Nov 2026):
- TEXT  -> OpenAI `text-embedding-3-small`, 1536-d: semantic search over a
  garment's description text.
- IMAGE -> SigLIP 2 base (`google/siglip2-base-patch16-224`), 768-d, run
  locally: visual similarity ("items like this one").

Vectors are L2-normalised so cosine distance is meaningful. Swapping a model
means a new (model_name, model_version) and a re-embed; vectors from
different models are never compared.

SigLIP needs PyTorch + transformers, installed only where the worker runs:
    uv sync --extra ml
Without them the worker still runs; image embeddings are skipped and logged.
"""

from __future__ import annotations

import hashlib
import io
import math
from dataclasses import dataclass
from typing import Any, Protocol

OPENAI_TEXT_MODEL = "text-embedding-3-small"
OPENAI_TEXT_DIMS = 1536
SIGLIP_MODEL = "google/siglip2-base-patch16-224"
SIGLIP_DIMS = 768


class EmbeddingError(RuntimeError):
    """Provider failed or is unavailable. Message is log-safe."""


@dataclass(frozen=True)
class EmbedderInfo:
    model_name: str
    model_version: str
    dimensions: int


class TextEmbedder(Protocol):
    info: EmbedderInfo

    def embed_texts(self, texts: list[str]) -> list[list[float]]: ...


class ImageEmbedder(Protocol):
    info: EmbedderInfo

    def embed_image(self, image: bytes) -> list[float]: ...


def l2_normalise(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def checksum_text(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


class OpenAITextEmbedder:
    def __init__(self, api_key: str, model: str = OPENAI_TEXT_MODEL, timeout: float = 30.0):
        from openai import OpenAI

        self._client = OpenAI(api_key=api_key, timeout=timeout, max_retries=2)
        self.info = EmbedderInfo(model, "v1", OPENAI_TEXT_DIMS)

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        try:
            result = self._client.embeddings.create(model=self.info.model_name, input=texts)
        except Exception as exc:  # noqa: BLE001
            raise EmbeddingError(f"OpenAI embedding request failed: {type(exc).__name__}") from exc
        vectors = [
            l2_normalise(list(d.embedding)) for d in sorted(result.data, key=lambda d: d.index)
        ]
        if any(len(v) != self.info.dimensions for v in vectors):
            raise EmbeddingError("OpenAI returned an unexpected embedding size.")
        return vectors


class SiglipImageEmbedder:
    """Loads the model once per process (~400 MB download on first use)."""

    def __init__(self, model_id: str = SIGLIP_MODEL, revision: str = "main") -> None:
        try:
            import torch
            from transformers import AutoImageProcessor, AutoModel
        except ImportError as exc:  # optional dependency group
            raise EmbeddingError(
                "Image embeddings need the 'ml' extra: uv sync --extra ml"
            ) from exc
        self._torch = torch
        self._processor = AutoImageProcessor.from_pretrained(model_id, revision=revision)
        self._model = AutoModel.from_pretrained(model_id, revision=revision).eval()
        self.info = EmbedderInfo(model_id, revision, SIGLIP_DIMS)

    def embed_image(self, image: bytes) -> list[float]:
        from PIL import Image

        with Image.open(io.BytesIO(image)) as img:
            rgb = img.convert("RGB")
        inputs = self._processor(images=rgb, return_tensors="pt")
        with self._torch.no_grad():
            features: Any = self._model.get_image_features(**inputs)
        vector = features[0].tolist()
        if len(vector) != self.info.dimensions:
            raise EmbeddingError(f"SigLIP returned {len(vector)} dims, expected {SIGLIP_DIMS}.")
        return l2_normalise(vector)


_text_embedder: TextEmbedder | None = None


def get_text_embedder() -> TextEmbedder:
    """Process-wide text embedder (API: query embedding; worker: garments)."""
    global _text_embedder
    if _text_embedder is None:
        from mylo_api.config import get_settings

        key = get_settings().openai_api_key
        if not key:
            raise EmbeddingError("MYLO_OPENAI_API_KEY is not set.")
        _text_embedder = OpenAITextEmbedder(key)
    return _text_embedder


def get_image_embedder() -> ImageEmbedder | None:
    """None when the optional ML stack isn't installed (image vectors skipped)."""
    try:
        return SiglipImageEmbedder()
    except EmbeddingError:
        return None
