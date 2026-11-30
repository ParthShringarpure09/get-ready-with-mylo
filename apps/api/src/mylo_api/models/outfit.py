"""`outfits` and `outfit_items`.

See `docs/architecture/database-design.md` §3.9, §3.10.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from mylo_api.db.base import Base
from mylo_api.db.mixins import CreatedAtMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from mylo_api.models.context import Context
    from mylo_api.models.feedback import FeedbackEvent
    from mylo_api.models.shopping import OutfitShoppingSuggestion
    from mylo_api.models.user import User
    from mylo_api.models.wardrobe import WardrobeItem


# Finalised with the Personal Stylist (approved 30 Nov 2026).
OUTFIT_STATUSES = ("GENERATED", "SAVED", "DISMISSED", "ARCHIVED")
OUTFIT_ROLES = ("top", "bottom", "one_piece", "outer", "shoes", "bag", "accessory")


class Outfit(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """A generated or user-managed outfit combination.

    `status`: GENERATED (shown in a chat) -> SAVED (kept by the user) ->
    ARCHIVED; DISMISSED when the user rejects it. Finalised with the
    Personal Stylist (30 Nov 2026 change control).

    `details` is the outfit as shown: a snapshot of every slot (item id,
    title, category) so a garment deleted later can be flagged rather than
    silently vanishing (its `outfit_items` row cascades away), plus the
    explanation, tips, gaps, visualisation hints, occasion and brief id.

    `(id, user_id)` is uniquely constrained in addition to the primary key
    so `feedback_events` can hold a composite FK to it.

    The composite FK to `contexts(id, user_id)` uses PostgreSQL 15+'s
    column-specific `ON DELETE SET NULL (context_id)` — nulling only
    `context_id` when the context is deleted, while leaving `user_id`
    (NOT NULL) untouched. A plain multi-column `SET NULL` would null out
    *both* referencing columns and be rejected by Postgres, since
    `user_id` is NOT NULL here; verified against our actual PostgreSQL 18
    instance (see `tests/test_category_and_ownership.py`).
    """

    __tablename__ = "outfits"
    __table_args__ = (
        UniqueConstraint("id", "user_id", name="uq_outfits_id_user_id"),
        ForeignKeyConstraint(
            ["context_id", "user_id"],
            ["contexts.id", "contexts.user_id"],
            ondelete="SET NULL (context_id)",
            name="context_user",
        ),
        CheckConstraint(f"status IN {OUTFIT_STATUSES}", name="status_valid"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    context_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), nullable=True, index=True
    )
    score: Mapped[float | None] = mapped_column(Numeric(6, 5), nullable=True)
    explanation: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    saved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_worn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    user: Mapped[User] = relationship(back_populates="outfits")
    # viewonly: see the matching note on Context.outfits — `user_id` is
    # already managed via the `user` relationship above.
    context: Mapped[Context | None] = relationship(viewonly=True)
    outfit_items: Mapped[list[OutfitItem]] = relationship(back_populates="outfit")
    # viewonly: see the matching note on Outfit.feedback_events's FK —
    # `feedback_events.user_id` is already managed via `FeedbackEvent.user`.
    feedback_events: Mapped[list[FeedbackEvent]] = relationship(viewonly=True)
    shopping_suggestions: Mapped[list[OutfitShoppingSuggestion]] = relationship(
        back_populates="outfit"
    )


class OutfitItem(Base):
    """Join table: the garments included in an outfit.

    Fields are exactly as approved (§3.10) — `outfit_id` +
    `wardrobe_item_id` as a composite primary key, `role`, `display_order`.
    No `id`/timestamp columns are added; none are in the approved spec.

    There is deliberately **no `user_id` column here** (per your decision):
    cross-user ownership (the outfit and the garment must belong to the
    same user) is instead enforced by a Postgres trigger added in the
    migration, not a composite FK.

    `role`: one of OUTFIT_ROLES (finalised 30 Nov 2026).

    ON DELETE: `outfit_id` -> `outfits.id` CASCADE (the join row is
    meaningless without its outfit). `wardrobe_item_id` ->
    `wardrobe_items.id` CASCADE — deleting a garment removes it from any
    outfit it appeared in, per §7.6 ("deleting a garment must account for
    its ... outfit associations"). Flagging this specifically: it means an
    outfit can end up with zero items if all its garments are deleted;
    confirm this is the intended behaviour.
    """

    __tablename__ = "outfit_items"
    __table_args__ = (CheckConstraint(f"role IN {OUTFIT_ROLES}", name="role_valid"),)

    outfit_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("outfits.id", ondelete="CASCADE"), primary_key=True
    )
    wardrobe_item_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("wardrobe_items.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    role: Mapped[str] = mapped_column(String(30), nullable=False)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False)

    outfit: Mapped[Outfit] = relationship(back_populates="outfit_items")
    wardrobe_item: Mapped[WardrobeItem] = relationship(back_populates="outfit_items")
