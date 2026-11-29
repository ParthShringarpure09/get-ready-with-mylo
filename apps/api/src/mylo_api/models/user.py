"""`users` — core account identity.

See `docs/architecture/database-design.md` §3.1.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from mylo_api.db.base import Base
from mylo_api.db.mixins import CreatedAtMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from mylo_api.models.capture import CaptureRecord
    from mylo_api.models.context import Context
    from mylo_api.models.feedback import FeedbackEvent
    from mylo_api.models.outfit import Outfit
    from mylo_api.models.preference import PreferenceProfile
    from mylo_api.models.profile import UserProfile
    from mylo_api.models.purchase import Purchase, PurchaseReceiptAsset
    from mylo_api.models.shopping import ShoppingList
    from mylo_api.models.subscription import Subscription, UsageRecord
    from mylo_api.models.wardrobe import WardrobeItem


USER_STATUSES = ("ACTIVE", "SUSPENDED", "PENDING_DELETION")


class User(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Core account identity.

    `status` allowed values were finalised in Phase 2 (approved 2026-11-29):
    `ACTIVE`, `SUSPENDED`, `PENDING_DELETION`, enforced by a named CHECK.
    Authentication is in-house (Argon2id + server-side sessions); see
    `docs/architecture/auth.md`. `password_hash` stays nullable so an
    identity provider can still be added later without a schema change.
    """

    __tablename__ = "users"
    __table_args__ = (CheckConstraint(f"status IN {USER_STATUSES}", name="status_valid"),)

    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    identity_provider_subject: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False)

    profile: Mapped[UserProfile | None] = relationship(back_populates="user", uselist=False)
    preference_profiles: Mapped[list[PreferenceProfile]] = relationship(back_populates="user")
    wardrobe_items: Mapped[list[WardrobeItem]] = relationship(back_populates="user")
    contexts: Mapped[list[Context]] = relationship(back_populates="user")
    outfits: Mapped[list[Outfit]] = relationship(back_populates="user")
    feedback_events: Mapped[list[FeedbackEvent]] = relationship(back_populates="user")
    capture_records: Mapped[list[CaptureRecord]] = relationship(back_populates="user")
    purchases: Mapped[list[Purchase]] = relationship(back_populates="user")
    purchase_receipt_assets: Mapped[list[PurchaseReceiptAsset]] = relationship(
        back_populates="user"
    )
    subscriptions: Mapped[list[Subscription]] = relationship(back_populates="user")
    usage_records: Mapped[list[UsageRecord]] = relationship(back_populates="user")
    shopping_lists: Mapped[list[ShoppingList]] = relationship(back_populates="user")
