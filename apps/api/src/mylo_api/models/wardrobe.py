"""`wardrobe_items` — garments confirmed as owned by a user.

See `docs/architecture/database-design.md` §3.5.
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Any

from sqlalchemy import CheckConstraint, ForeignKey, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from mylo_api.db.base import Base
from mylo_api.db.mixins import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from mylo_api.models.asset import GarmentAsset
    from mylo_api.models.category import Category
    from mylo_api.models.embedding import Embedding
    from mylo_api.models.outfit import OutfitItem
    from mylo_api.models.user import User


AVAILABILITY_STATUSES = ("AVAILABLE", "IN_LAUNDRY", "STORED_AWAY", "RETIRED")
ITEM_SOURCES = ("MANUAL", "PHOTO_CAPTURE", "SEED")


class WardrobeItem(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A garment a user has confirmed they own.

    There is deliberately no `ownership_state` column: ownership is implied
    by the row's existence. Allowed values were finalised in Phase 2
    (approved 2026-11-29) and are enforced by named CHECK constraints:

    - `availability_status`: `AVAILABLE`, `IN_LAUNDRY`, `STORED_AWAY`,
      `RETIRED` (the set proposed in design §3.5).
    - `source`: `MANUAL` (user-entered), `PHOTO_CAPTURE` (confirmed from a
      photo capture), `SEED` (development seed data). Clients can only
      create `MANUAL` items; the server sets the others.

    Leaf-category assignment is enforced by a Postgres trigger (added in
    the migration), not a table constraint.

    ON DELETE: `user_id` -> `users.id` CASCADE; `category_id` ->
    `categories.id` RESTRICT (explicitly required — referenced categories
    must not be deletable while garments depend on them).
    """

    __tablename__ = "wardrobe_items"
    __table_args__ = (
        CheckConstraint(
            f"availability_status IN {AVAILABILITY_STATUSES}", name="availability_status_valid"
        ),
        CheckConstraint(f"source IN {ITEM_SOURCES}", name="source_valid"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    category_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("categories.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    attributes: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    availability_status: Mapped[str] = mapped_column(String(30), nullable=False)
    source: Mapped[str] = mapped_column(String(30), nullable=False)

    user: Mapped[User] = relationship(back_populates="wardrobe_items")
    category: Mapped[Category] = relationship(back_populates="wardrobe_items")
    garment_assets: Mapped[list[GarmentAsset]] = relationship(back_populates="wardrobe_item")
    embeddings: Mapped[list[Embedding]] = relationship(back_populates="wardrobe_item")
    outfit_items: Mapped[list[OutfitItem]] = relationship(back_populates="wardrobe_item")
