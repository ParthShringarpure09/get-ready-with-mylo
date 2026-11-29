"""POST /search — hybrid search inside the caller's own wardrobe."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from mylo_api.auth.deps import Auth, DbSession
from mylo_api.core import ai_budget
from mylo_api.intelligence.embeddings import EmbeddingError, TextEmbedder, get_text_embedder
from mylo_api.search import service
from mylo_api.wardrobe.schemas import Availability, ItemOut

router = APIRouter(tags=["search"])


def text_embedder_dep() -> TextEmbedder | None:
    try:
        return get_text_embedder()
    except EmbeddingError:
        return None  # search degrades to keyword + filters, and says so


class SearchFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)
    availability_status: list[Availability] = Field(default_factory=list)


class SearchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str | None = Field(default=None, max_length=300)
    like_item_id: uuid.UUID | None = None
    filters: SearchFilters = Field(default_factory=SearchFilters)
    limit: int = Field(default=20, ge=1, le=50)


class SearchHitOut(BaseModel):
    item: ItemOut
    score: float
    signals: dict[str, float]


class SearchOut(BaseModel):
    results: list[SearchHitOut]
    semantic_used: bool
    notes: list[str]


@router.post("/search", response_model=SearchOut)
def search(
    body: SearchIn,
    auth: Auth,
    db: DbSession,
    embedder: Annotated[TextEmbedder | None, Depends(text_embedder_dep)],
) -> Any:
    # Query embeddings are a paid call too (tiny, not recorded): skip them
    # once the month's AI budget is used up, and fall back to keywords.
    if embedder is not None and body.query and ai_budget.is_exhausted(db):
        embedder = None
    result = service.search(
        db,
        auth.user.id,
        query=body.query,
        like_item_id=body.like_item_id,
        category_ids=body.filters.category_ids,
        availability_status=list(body.filters.availability_status),
        limit=body.limit,
        text_embedder=embedder,
    )
    return SearchOut(
        results=[
            SearchHitOut(
                item=ItemOut.model_validate(h.item), score=round(h.score, 6), signals=h.signals
            )
            for h in result.hits
        ],
        semantic_used=result.semantic_used,
        notes=result.notes,
    )
