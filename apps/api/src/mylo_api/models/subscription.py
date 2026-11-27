"""`subscriptions`, `subscription_plans`, `usage_records`.

See `docs/architecture/database-design.md` §3.14, §3.15, §3.20.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from mylo_api.db.base import Base
from mylo_api.db.mixins import CreatedAtMixin, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from mylo_api.models.user import User


class SubscriptionPlan(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """An application-managed subscription plan definition.

    `code` is the stable external identifier for a plan; `features` is
    unstructured JSONB (no fixed schema given in the design doc).
    """

    __tablename__ = "subscription_plans"

    code: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    features: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False)

    subscriptions: Mapped[list[Subscription]] = relationship(back_populates="plan")


class Subscription(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A user's subscription relationship with the application.

    `stripe_subscription_id` is a plain `UNIQUE` column: Postgres already
    treats multiple `NULL`s as distinct, so "unique when non-null" (§6)
    holds with no partial index needed.

    `status` has **no CHECK constraint** — no candidate values are given
    anywhere in the design doc; lifecycle/reconciliation behaviour is
    explicitly unresolved (§3.14, §11). External subscription IDs
    (Stripe-sourced) must be treated and validated as untrusted input at
    the application layer — a DB column cannot enforce that.

    ON DELETE: `user_id` -> `users.id` CASCADE; `plan_id` ->
    `subscription_plans.id` RESTRICT (a plan referenced by any subscription
    cannot be deleted, preventing orphaned billing records).
    """

    __tablename__ = "subscriptions"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    plan_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("subscription_plans.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    stripe_customer_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    stripe_subscription_id: Mapped[str | None] = mapped_column(
        String(255), unique=True, nullable=True
    )
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    period_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    user: Mapped[User] = relationship(back_populates="subscriptions")
    plan: Mapped[SubscriptionPlan] = relationship(back_populates="subscriptions")


class UsageRecord(UUIDPrimaryKeyMixin, Base):
    """Usage of an application feature over a defined period.

    `feature` has no CHECK constraint (open vocabulary; "exact feature
    names ... remain to be finalised", §3.15, §11) — it is tracked as free
    text, not an enumerated value, so no CHECK is appropriate even under
    the "explicitly approved values only" policy.

    ON DELETE: `user_id` -> `users.id` CASCADE.
    """

    __tablename__ = "usage_records"
    __table_args__ = (
        UniqueConstraint(
            "user_id", "feature", "period_start", "period_end", name="user_feature_period"
        ),
        CheckConstraint("usage_count >= 0", name="usage_count_non_negative"),
        CheckConstraint("period_end > period_start", name="period_end_after_period_start"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    feature: Mapped[str] = mapped_column(String(100), nullable=False)
    usage_count: Mapped[int] = mapped_column(Integer, nullable=False)
    period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    user: Mapped[User] = relationship(back_populates="usage_records")
