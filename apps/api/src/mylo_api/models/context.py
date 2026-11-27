"""`contexts` — circumstances in which an outfit is requested/generated.

See `docs/architecture/database-design.md` §3.8.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from mylo_api.db.base import Base
from mylo_api.db.mixins import CreatedAtMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from mylo_api.models.outfit import Outfit
    from mylo_api.models.user import User


class Context(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """The circumstances (occasion, weather, location) an outfit was generated for.

    A weather *snapshot* is stored (not just a location to re-fetch weather
    for later). Exact JSON structures for `location`/`weather_snapshot` are
    unresolved (§3.8, §11) — stored as unstructured JSONB.

    `(id, user_id)` is uniquely constrained in addition to the primary key,
    so `outfits` can hold a composite foreign key to it for cross-user
    integrity (decision: composite FKs where practical, §5).

    ON DELETE: `user_id` -> `users.id` CASCADE.
    """

    __tablename__ = "contexts"
    __table_args__ = (UniqueConstraint("id", "user_id", name="uq_contexts_id_user_id"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    occasion: Mapped[str | None] = mapped_column(String(100), nullable=True)
    dress_code: Mapped[str | None] = mapped_column(String(50), nullable=True)
    location: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    event_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    weather_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    weather_source: Mapped[str | None] = mapped_column(String(100), nullable=True)

    user: Mapped[User] = relationship(back_populates="contexts")
    # viewonly: `outfits.user_id` is already written via `Outfit.user`; this
    # composite-FK-backed collection is read/navigation only, to avoid two
    # relationships both trying to manage the same column (see SQLAlchemy's
    # overlapping-relationship warning).
    outfits: Mapped[list[Outfit]] = relationship(viewonly=True)
