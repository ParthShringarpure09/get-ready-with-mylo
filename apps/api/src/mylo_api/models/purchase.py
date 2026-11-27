"""`purchases` and `purchase_receipt_assets`.

Purchases are independent of wardrobe ownership — confirming a purchase
never automatically creates a `wardrobe_items` row. See
`docs/architecture/database-design.md` §3.13, §3.19.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    CHAR,
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from mylo_api.db.base import Base
from mylo_api.db.mixins import CreatedAtMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from mylo_api.models.user import User


class PurchaseReceiptAsset(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Metadata for an uploaded purchase receipt file.

    Kept separate from `garment_assets` by design (§3.19). File bytes live
    in object storage; this table stores metadata and the object key only.

    `(id, user_id)` is uniquely constrained in addition to the primary key
    so `purchases` can hold a composite FK to it.

    ON DELETE: `user_id` -> `users.id` CASCADE.
    """

    __tablename__ = "purchase_receipt_assets"
    __table_args__ = (
        UniqueConstraint("id", "user_id", name="uq_purchase_receipt_assets_id_user_id"),
        CheckConstraint("file_size_bytes >= 0", name="file_size_bytes_non_negative"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    object_key: Mapped[str] = mapped_column(String(512), unique=True, nullable=False)
    mime_type: Mapped[str] = mapped_column(String(100), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    checksum: Mapped[str | None] = mapped_column(String(64), nullable=True)

    user: Mapped[User] = relationship(back_populates="purchase_receipt_assets")
    # viewonly: `purchases.user_id` is already managed via `Purchase.user`;
    # this composite-FK-backed collection is read/navigation only.
    purchases: Mapped[list[Purchase]] = relationship(viewonly=True)


class Purchase(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """A purchase record, independent of confirmed wardrobe ownership.

    `status` has **no CHECK constraint**: §11's unresolved-decisions table
    explicitly lists "Purchase status" as unresolved ("confirm allowed
    values and transitions"), despite §3.13 giving an initial list —
    treated conservatively as not yet approved for enforcement.

    The composite FK to `purchase_receipt_assets(id, user_id)` uses
    PostgreSQL 15+'s column-specific `ON DELETE SET NULL (receipt_asset_id)`
    — nulling only `receipt_asset_id` when the receipt asset is deleted,
    leaving `user_id` (NOT NULL) untouched. A plain multi-column `SET NULL`
    would null both columns and be rejected by Postgres.

    ON DELETE: `user_id` -> `users.id` CASCADE.
    """

    __tablename__ = "purchases"
    __table_args__ = (
        ForeignKeyConstraint(
            ["receipt_asset_id", "user_id"],
            ["purchase_receipt_assets.id", "purchase_receipt_assets.user_id"],
            ondelete="SET NULL (receipt_asset_id)",
            name="receipt_asset_user",
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    merchant: Mapped[str | None] = mapped_column(String(255), nullable=True)
    purchase_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    total: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
    currency: Mapped[str] = mapped_column(CHAR(3), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    receipt_asset_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)

    user: Mapped[User] = relationship(back_populates="purchases")
    # viewonly: see the matching note on PurchaseReceiptAsset.purchases —
    # `user_id` is already managed via the `user` relationship above.
    receipt_asset: Mapped[PurchaseReceiptAsset | None] = relationship(viewonly=True)
