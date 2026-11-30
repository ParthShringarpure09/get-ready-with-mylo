"""The set of AI providers a worker uses. Built once per worker process;
tests pass fakes. Providers are created lazily so a worker can run analysis
without image generation configured, and vice versa."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from mylo_api.intelligence.analyzer import GarmentAnalyzer
from mylo_api.intelligence.embeddings import ImageEmbedder, TextEmbedder
from mylo_api.intelligence.reconstruction import GarmentImageGenerator


@dataclass
class Providers:
    analyzer: GarmentAnalyzer
    generator: GarmentImageGenerator
    text_embedder: TextEmbedder
    image_embedder: ImageEmbedder | None = None  # optional ML stack
    # Personal Stylist: mylo_api.stylist.pipeline.StylistProviders (model,
    # places, weather). None on workers that don't style.
    stylist: Any = None
