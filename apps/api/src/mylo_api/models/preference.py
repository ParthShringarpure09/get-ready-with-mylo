"""`preference_profiles` — user preferences, provenance and history.

See `docs/architecture/database-design.md` §3.3.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Numeric, String, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from mylo_api.db.base import Base
from mylo_api.db.mixins import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from mylo_api.models.user import User


# Finalised with the Personal Stylist (30 Nov 2026): what the user told us
# versus what we inferred from their behaviour. Kept apart everywhere.
PREFERENCE_PROVENANCE = ("USER_STATED", "INFERRED")


class PreferenceProfile(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A single user preference value, with history.

    History rule: a current preference has `effective_to = NULL`. At most
    one current preference may exist per `(user_id, preference_key)`,
    enforced by the partial unique index below. When a preference changes,
    the application must close the previous row (`effective_to`) and insert
    a new one rather than overwriting it.

    `preference_key` and `provenance` are unbounded `VARCHAR` — the design
    doc gives no length for either. `confidence` is an unconstrained
    `NUMERIC`; its intended 0–1 range is explicitly unresolved (§7.4), so no
    CHECK is added. Allowed `provenance` values are also unresolved
    (§3.3) — no CHECK constraint.

    ON DELETE: `user_id` -> `users.id` CASCADE.
    """

    __tablename__ = "preference_profiles"
    __table_args__ = (
        Index(
            "uq_preference_profiles_current_per_user_key",
            "user_id",
            "preference_key",
            unique=True,
            postgresql_where=text("effective_to IS NULL"),
        ),
        CheckConstraint(f"provenance IN {PREFERENCE_PROVENANCE}", name="provenance_valid"),
        CheckConstraint(
            "confidence IS NULL OR (confidence >= 0 AND confidence <= 1)", name="confidence_range"
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    preference_key: Mapped[str] = mapped_column(String, nullable=False)
    value: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    confidence: Mapped[float | None] = mapped_column(Numeric, nullable=True)
    provenance: Mapped[str] = mapped_column(String, nullable=False)
    effective_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    effective_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    user: Mapped[User] = relationship(back_populates="preference_profiles")
