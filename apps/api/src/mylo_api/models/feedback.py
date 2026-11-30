"""`feedback_events` — user feedback/interactions with generated outfits.

See `docs/architecture/database-design.md` §3.11.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, String, Text
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from mylo_api.db.base import Base
from mylo_api.db.mixins import UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from mylo_api.models.outfit import Outfit
    from mylo_api.models.user import User


# Finalised with the Personal Stylist (30 Nov 2026). SKIPPED is never read
# as negative; SELECTED = picked as the replacement in a swap.
FEEDBACK_EVENTS = (
    "LIKED",
    "DISLIKED",
    "SAVED",
    "UNSAVED",
    "WORN",
    "SKIPPED",
    "SELECTED",
    "SWAPPED",
    "ANOTHER_LOOK",
)


class FeedbackEvent(UUIDPrimaryKeyMixin, Base):
    """One feedback/interaction event about an outfit. Event-based: never
    overwritten. A `SKIPPED` event must not be treated as negative feedback
    by application logic (a DB-level concern cannot enforce that; it's a
    note for the service layer).

    `event_type` has **no CHECK constraint**: design §3.11 calls
    `LIKED`/`DISLIKED`/`SAVED`/`WORN`/`SKIPPED` "initial event concepts"
    and says exact semantics "remain to be finalised" — explicitly
    unresolved (also listed in §11's unresolved-decisions table).

    Cross-user integrity: `(outfit_id, user_id)` is a composite FK into
    `outfits(id, user_id)`, guaranteeing the feedback's user matches the
    outfit's owner. No separate single-column FK on `outfit_id` is needed
    (the composite one already validates it); `user_id` additionally has
    its own single-column FK to `users.id`.

    ON DELETE: composite FK CASCADE (deleting an outfit removes its
    feedback); `user_id` -> `users.id` CASCADE.
    """

    __tablename__ = "feedback_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["outfit_id", "user_id"],
            ["outfits.id", "outfits.user_id"],
            ondelete="CASCADE",
            name="outfit_user",
        ),
        CheckConstraint(f"event_type IN {FEEDBACK_EVENTS}", name="event_type_valid"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    outfit_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(30), nullable=False)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    impression_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)

    user: Mapped[User] = relationship(back_populates="feedback_events")
    # viewonly: `user_id` is already managed via the `user` relationship
    # above; this composite-FK-backed relationship is read/navigation only.
    outfit: Mapped[Outfit] = relationship(viewonly=True)
