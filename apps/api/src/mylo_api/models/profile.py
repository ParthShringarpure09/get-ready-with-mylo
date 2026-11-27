"""`user_profiles` — one profile per user.

See `docs/architecture/database-design.md` §3.2.
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Any

from sqlalchemy import ForeignKey, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from mylo_api.db.base import Base
from mylo_api.db.mixins import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from mylo_api.models.user import User


class UserProfile(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Profile, sizing preferences and application settings for a user.

    `settings`'s exact JSON structure is not yet finalised (design §3.2);
    stored as JSONB with no schema enforced here.

    ON DELETE: `user_id` -> `users.id` CASCADE — a profile has no meaning
    without its user.
    """

    __tablename__ = "user_profiles"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    style_preferences: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    sizing_preferences: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    locale: Mapped[str] = mapped_column(String(20), nullable=False)
    settings: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)

    user: Mapped[User] = relationship(back_populates="profile")
