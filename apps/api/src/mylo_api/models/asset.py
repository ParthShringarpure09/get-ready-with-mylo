"""`garment_assets` — image/asset metadata for wardrobe garments.

File bytes live in object storage; PostgreSQL stores metadata and the
object key only. See `docs/architecture/database-design.md` §3.6.
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Any

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from mylo_api.db.base import Base
from mylo_api.db.mixins import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from mylo_api.models.wardrobe import WardrobeItem

ASSET_TYPES = ("ORIGINAL", "PROCESSED", "THUMBNAIL")
PROCESSING_STATUSES = ("PENDING", "PROCESSING", "COMPLETED", "FAILED")


class GarmentAsset(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Metadata for one image/asset belonging to a wardrobe garment.

    `asset_type` and `processing_status` are stated plainly in the design
    doc (not hedged as "proposed"/"initial concepts"), so CHECK constraints
    are enforced for both. `model_version` is nullable: original uploads
    have no processing model yet.

    ON DELETE: `wardrobe_item_id` -> `wardrobe_items.id` CASCADE — an
    asset has no meaning without its garment.
    """

    __tablename__ = "garment_assets"
    __table_args__ = (
        CheckConstraint(f"asset_type IN {ASSET_TYPES}", name="asset_type_valid"),
        CheckConstraint(
            f"processing_status IN {PROCESSING_STATUSES}", name="processing_status_valid"
        ),
        CheckConstraint("file_size_bytes >= 0", name="file_size_bytes_non_negative"),
    )

    wardrobe_item_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("wardrobe_items.id", ondelete="CASCADE"), nullable=False, index=True
    )
    object_key: Mapped[str] = mapped_column(String(512), unique=True, nullable=False)
    asset_type: Mapped[str] = mapped_column(String(30), nullable=False)
    dimensions: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    checksum: Mapped[str | None] = mapped_column(String(64), nullable=True)
    processing_status: Mapped[str] = mapped_column(String(30), nullable=False)
    model_version: Mapped[str | None] = mapped_column(String(100), nullable=True)
    mime_type: Mapped[str] = mapped_column(String(100), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)

    wardrobe_item: Mapped[WardrobeItem] = relationship(back_populates="garment_assets")
