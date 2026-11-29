"""`embeddings` — garment-level vectors for multimodal retrieval.

See `docs/architecture/database-design.md` §3.7 and §11, and the Phase 3c
change record in `docs/architecture/search.md`.

Approved 29 Nov 2026 (Phase 1 decisions 4 and 5):
- IMAGE: SigLIP 2 base (`google/siglip2-base-patch16-224`), 768 dimensions.
- TEXT: OpenAI `text-embedding-3-small`, 1536 dimensions.

One untyped `app.vector` column holds both; `dimensions` records the size
and a CHECK ties it to the stored vector. No ANN index: every search is
within one user's wardrobe (tens to hundreds of rows), where an exact scan
after the owner filter is both faster and fully accurate. Revisit if
wardrobes grow to many thousands of items.
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from mylo_api.db.base import Base
from mylo_api.db.mixins import CreatedAtMixin, UUIDPrimaryKeyMixin
from mylo_api.db.types import AppVector

if TYPE_CHECKING:
    from mylo_api.models.wardrobe import WardrobeItem


class Embedding(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """One vector per (garment, modality, model, model version).

    `modality` has a CHECK constraint restricting it to `IMAGE`/`TEXT` —
    confirmed by you as the two approved initial modalities, overriding my
    earlier conservative read of design §3.7's "initial modalities" wording.

    ON DELETE: `wardrobe_item_id` -> `wardrobe_items.id` CASCADE.
    """

    __tablename__ = "embeddings"
    __table_args__ = (
        UniqueConstraint(
            "wardrobe_item_id",
            "modality",
            "model_name",
            "model_version",
            name="embedding_identity",
        ),
        CheckConstraint("modality IN ('IMAGE', 'TEXT')", name="modality_valid"),
        CheckConstraint(
            "dimensions > 0 AND app.vector_dims(embedding) = dimensions",
            name="dimensions_match",
        ),
    )

    wardrobe_item_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("wardrobe_items.id", ondelete="CASCADE"), nullable=False, index=True
    )
    modality: Mapped[str] = mapped_column(String(20), nullable=False)
    model_name: Mapped[str] = mapped_column(String(100), nullable=False)
    model_version: Mapped[str] = mapped_column(String(100), nullable=False)
    embedding: Mapped[list[float]] = mapped_column(AppVector(), nullable=False)
    dimensions: Mapped[int] = mapped_column(Integer, nullable=False)
    # SHA-256 of the exact text or image bytes embedded; lets the worker skip
    # re-embedding when nothing changed.
    source_checksum: Mapped[str] = mapped_column(String(64), nullable=False)

    wardrobe_item: Mapped[WardrobeItem] = relationship(back_populates="embeddings")
