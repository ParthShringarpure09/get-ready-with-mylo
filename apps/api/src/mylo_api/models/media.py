"""`media_uploads` — original photos a user uploads for garment capture.

Infrastructure table added in Phase 3a under change control (see
`docs/architecture/garment-capture.md`). Not one of the 20 product entities.

Why a new table: `garment_assets` requires a `wardrobe_item_id`, but an
uploaded photo exists *before* any garment is confirmed, and one photo can
yield several garments. The original stays here; each confirmed garment
gets its own crop as a `garment_assets` row.

File bytes live in object storage; only metadata and the object key are
stored. ON DELETE: `user_id` -> `users.id` CASCADE (storage objects must
be removed by the account-deletion workflow).
"""

from __future__ import annotations

import uuid

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from mylo_api.db.base import Base
from mylo_api.db.mixins import CreatedAtMixin, UUIDPrimaryKeyMixin


class MediaUpload(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "media_uploads"
    __table_args__ = (
        # Same photo uploaded twice by the same user is detected, not re-processed.
        UniqueConstraint("user_id", "checksum", name="uq_media_uploads_user_checksum"),
        # Supports composite (id, user_id) foreign keys from processing_jobs.
        UniqueConstraint("id", "user_id", name="uq_media_uploads_id_user_id"),
        CheckConstraint("file_size_bytes >= 0", name="file_size_bytes_non_negative"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    object_key: Mapped[str] = mapped_column(String(512), unique=True, nullable=False)
    mime_type: Mapped[str] = mapped_column(String(100), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    width: Mapped[int] = mapped_column(Integer, nullable=False)
    height: Mapped[int] = mapped_column(Integer, nullable=False)
