"""`embeddings` — INCOMPLETE SCAFFOLD. Vector column intentionally omitted.

See `docs/architecture/database-design.md` §3.7 and §11.

The embedding model and vector dimension have not been approved (CLIP and
SigLIP are candidates, not decisions). Per design §14, this entity may be
represented in the codebase "only if it can be done without guessing the
unresolved vector dimension or model strategy" — so this module defines
every approved metadata field and the stated uniqueness constraint, and
deliberately does **not** define:

- the `embedding` vector column itself,
- any vector dimension,
- any vector similarity index,
- any embedding model selection.

Those require a separate, explicitly-approved follow-up migration once the
model and dimension are decided. Do not add the `pgvector` Python package or
a `Vector(...)` column to this file until that decision lands.
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from mylo_api.db.base import Base
from mylo_api.db.mixins import CreatedAtMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from mylo_api.models.wardrobe import WardrobeItem


class Embedding(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Garment-level embedding metadata — INCOMPLETE, see module docstring.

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
    )

    wardrobe_item_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("wardrobe_items.id", ondelete="CASCADE"), nullable=False, index=True
    )
    modality: Mapped[str] = mapped_column(String(20), nullable=False)
    model_name: Mapped[str] = mapped_column(String(100), nullable=False)
    model_version: Mapped[str] = mapped_column(String(100), nullable=False)

    wardrobe_item: Mapped[WardrobeItem] = relationship(back_populates="embeddings")
