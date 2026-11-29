"""Hybrid wardrobe search, always inside one user's wardrobe.

Signals, fused with Reciprocal Rank Fusion (score = sum of 1 / (60 + rank)):

1. Structured filters (SQL): hard constraints applied first.
2. Keyword (BM25 over each garment's search text): exact words, names.
3. Semantic text (cosine over TEXT embeddings): meaning, not wording.
4. Visual similarity (cosine over IMAGE embeddings, else TEXT) when the
   query is "items like this one".

Why BM25 in Python, not Postgres full-text: a wardrobe is tens to hundreds
of items, and the search text is built from JSON attributes. Move to a
stored tsvector column if wardrobes grow large.
"""

from __future__ import annotations

import math
import re
import uuid
from collections import Counter
from dataclasses import dataclass, field

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from mylo_api.core.errors import ApiError
from mylo_api.db.types import vector_literal
from mylo_api.intelligence.embeddings import EmbeddingError, TextEmbedder
from mylo_api.intelligence.garment_text import build_search_text
from mylo_api.models.category import Category
from mylo_api.models.wardrobe import WardrobeItem
from mylo_api.wardrobe.service import get_item

RRF_K = 60
MAX_CANDIDATES = 2000
_TOKEN = re.compile(r"[a-z0-9]+")
_STOP = {"a", "an", "the", "for", "of", "and", "or", "in", "on", "to", "with", "my", "me", "i"}


def tokens(s: str) -> list[str]:
    return [t for t in _TOKEN.findall(s.lower()) if t not in _STOP]


@dataclass
class Hit:
    item: WardrobeItem
    score: float = 0.0
    signals: dict[str, float] = field(default_factory=dict)  # signal -> raw score


def _bm25(query: str, docs: dict[uuid.UUID, str], k1: float = 1.2, b: float = 0.75):
    q = set(tokens(query))
    if not q or not docs:
        return {}
    toks = {i: tokens(d) for i, d in docs.items()}
    avg = sum(len(t) for t in toks.values()) / len(toks) or 1.0
    n = len(toks)
    df = Counter(term for t in toks.values() for term in set(t) if term in q)
    scores = {}
    for i, t in toks.items():
        tf = Counter(t)
        s = 0.0
        for term in q:
            if tf[term]:
                idf = math.log(1 + (n - df[term] + 0.5) / (df[term] + 0.5))
                s += idf * tf[term] * (k1 + 1) / (tf[term] + k1 * (1 - b + b * len(t) / avg))
        if s > 0:
            scores[i] = s
    return scores


def _vector_similarities(
    db: Session,
    user_id: uuid.UUID,
    vector: list[float],
    modality: str,
    model_name: str,
    candidate_ids: list[uuid.UUID],
    exclude: uuid.UUID | None = None,
) -> dict[uuid.UUID, float]:
    if not candidate_ids:
        return {}
    rows = db.execute(
        text(
            """
            SELECT e.wardrobe_item_id,
                   1 - (e.embedding OPERATOR(app.<=>) CAST(:q AS app.vector)) AS similarity
            FROM app.embeddings e
            JOIN app.wardrobe_items w ON w.id = e.wardrobe_item_id
            WHERE w.user_id = :user_id
              AND e.modality = :modality
              AND e.model_name = :model_name
              AND e.dimensions = :dims
              AND e.wardrobe_item_id = ANY(:ids)
              AND (CAST(:exclude AS uuid) IS NULL OR e.wardrobe_item_id <> CAST(:exclude AS uuid))
            ORDER BY e.embedding OPERATOR(app.<=>) CAST(:q AS app.vector)
            LIMIT 200
            """
        ),
        {
            "q": vector_literal(vector),
            "user_id": user_id,
            "modality": modality,
            "model_name": model_name,
            "dims": len(vector),
            "ids": candidate_ids,
            "exclude": exclude,
        },
    ).all()
    return {r[0]: float(r[1]) for r in rows}


def _stored_vector(db: Session, item_id: uuid.UUID) -> tuple[list[float], str, str] | None:
    """The item's IMAGE vector if it has one, else its TEXT vector."""
    row = db.execute(
        text(
            """
            SELECT CAST(embedding AS text), modality, model_name FROM app.embeddings
            WHERE wardrobe_item_id = :id
            ORDER BY CASE modality WHEN 'IMAGE' THEN 0 ELSE 1 END, created_at DESC
            LIMIT 1
            """
        ),
        {"id": item_id},
    ).first()
    if row is None:
        return None
    vec = [float(v) for v in row[0].strip("[]").split(",")]
    return vec, row[1], row[2]


@dataclass
class SearchResult:
    hits: list[Hit]
    semantic_used: bool
    notes: list[str]


def search(
    db: Session,
    user_id: uuid.UUID,
    *,
    query: str | None,
    like_item_id: uuid.UUID | None,
    category_ids: list[uuid.UUID],
    availability_status: list[str],
    limit: int,
    text_embedder: TextEmbedder | None,
) -> SearchResult:
    if not (query and query.strip()) and like_item_id is None:
        raise ApiError(422, "empty_query", "Give a query, an item to match, or both.")

    stmt = (
        select(WardrobeItem, Category.name)
        .join(Category, Category.id == WardrobeItem.category_id)
        .where(WardrobeItem.user_id == user_id)
    )
    if category_ids:
        stmt = stmt.where(WardrobeItem.category_id.in_(category_ids))
    if availability_status:
        stmt = stmt.where(WardrobeItem.availability_status.in_(availability_status))
    rows = db.execute(stmt.limit(MAX_CANDIDATES)).all()
    items = {item.id: item for item, _ in rows}
    hits = {i: Hit(item=it) for i, it in items.items()}
    ids = list(items)
    notes: list[str] = []
    rankings: dict[str, dict[uuid.UUID, float]] = {}

    if query and query.strip():
        docs = {
            item.id: build_search_text(item.title, cat, item.attributes or {}) for item, cat in rows
        }
        rankings["keyword"] = _bm25(query, docs)
        if text_embedder is None:
            notes.append("Semantic search unavailable right now; showing keyword matches.")
        else:
            try:
                [qvec] = text_embedder.embed_texts([query.strip()])
                rankings["semantic"] = _vector_similarities(
                    db, user_id, qvec, "TEXT", text_embedder.info.model_name, ids
                )
            except EmbeddingError as exc:
                notes.append(f"Semantic search unavailable: {exc}")

    if like_item_id is not None:
        get_item(db, user_id, like_item_id)  # 404 unless it's the caller's own item
        stored = _stored_vector(db, like_item_id)
        if stored is None:
            notes.append("That item has no embeddings yet; try again shortly.")
        else:
            vec, modality, model = stored
            rankings["similar"] = _vector_similarities(
                db, user_id, vec, modality, model, ids, exclude=like_item_id
            )

    for signal, scores in rankings.items():
        ordered = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
        for rank, (item_id, raw) in enumerate(ordered, start=1):
            if item_id in hits:
                hits[item_id].score += 1 / (RRF_K + rank)
                hits[item_id].signals[signal] = round(raw, 4)

    ranked = sorted((h for h in hits.values() if h.signals), key=lambda h: h.score, reverse=True)
    return SearchResult(hits=ranked[:limit], semantic_used="semantic" in rankings, notes=notes)
