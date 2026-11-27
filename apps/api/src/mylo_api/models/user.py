"""`users` — core account identity.

See `docs/architecture/database-design.md` §3.1.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import String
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


class User(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Core account identity.

    `status` (account lifecycle) has no CHECK constraint: the design doc
    gives no candidate values at all for it, and explicitly says it
    "require[s] a named CHECK constraint once the allowed values are
    finalised" — unresolved, so the column is left as plain `VARCHAR(30)`.
    `password_hash` is nullable to support identity-provider authentication;
    authentication provider selection is not finalised (unresolved).
    """

    __tablename__ = "users"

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
