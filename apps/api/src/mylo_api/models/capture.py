"""`capture_records` — extracted info from capture sources (screenshots, receipts).

See `docs/architecture/database-design.md` §3.12.
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Any

from sqlalchemy import CheckConstraint, ForeignKey, Numeric, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from mylo_api.db.base import Base
from mylo_api.db.mixins import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from mylo_api.models.user import User

REVIEW_STATUSES = ("PENDING", "CONFIRMED", "REJECTED")


class CaptureRecord(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Information extracted from a user-provided capture source, for review.

    A confirmed capture does not automatically create a wardrobe item —
    that is an explicit, separate user action (application-layer concern).

    `review_status` is stated plainly (§3.12), so it gets a CHECK
    constraint. `source_type` has **no CHECK**: no candidate values are
    given anywhere in the design doc ("remain to be finalised").
    `confidence`'s 0–1 range is an explicit numeric rule (not an
    enumerated value), so it is enforced.

    ON DELETE: `user_id` -> `users.id` CASCADE.
    """

    __tablename__ = "capture_records"
    __table_args__ = (
        CheckConstraint(f"review_status IN {REVIEW_STATUSES}", name="review_status_valid"),
        CheckConstraint(
            "confidence IS NULL OR (confidence >= 0 AND confidence <= 1)",
            name="confidence_range",
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_type: Mapped[str] = mapped_column(String(30), nullable=False)
    source_reference: Mapped[str | None] = mapped_column(Text, nullable=True)
    extracted_fields: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    confidence: Mapped[float | None] = mapped_column(Numeric(5, 4), nullable=True)
    review_status: Mapped[str] = mapped_column(String(30), nullable=False)

    user: Mapped[User] = relationship(back_populates="capture_records")
