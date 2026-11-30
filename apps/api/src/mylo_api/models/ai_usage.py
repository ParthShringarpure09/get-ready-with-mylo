"""`ai_usage_events` — one row per paid AI call, for the global spending cap.

Not in the approved design (new operational table, change record in
docs/architecture/operations.md). Rows are written *before* the provider
is called (a reservation), so the cap holds even if the worker crashes
mid-call. Costs are estimates from settings, not invoices.

ON DELETE: `user_id` -> `users.id` SET NULL. Spend must survive account
deletion (otherwise deleting accounts would reset the month's total), and
once the link is cleared the row holds no personal data. `job_id` has no
foreign key for the same reason: the job row is deleted with its user.
"""

from __future__ import annotations

import uuid
from decimal import Decimal

from sqlalchemy import CheckConstraint, ForeignKey, Index, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from mylo_api.db.base import Base
from mylo_api.db.mixins import CreatedAtMixin, UUIDPrimaryKeyMixin

AI_OPERATIONS = (
    "GARMENT_PHOTO_ANALYSIS",
    "GARMENT_RECONSTRUCTION",
    "GARMENT_EMBEDDING",
    "ASSISTANT_CHAT",
    "RECEIPT_READING",
    "GUIDE_CHAT",
    "STYLING_TURN",
)


class AiUsageEvent(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "ai_usage_events"
    __table_args__ = (
        CheckConstraint(f"operation IN {AI_OPERATIONS}", name="operation_valid"),
        CheckConstraint("estimated_cost_usd >= 0", name="cost_non_negative"),
        # The cap's query: "sum of this month's rows".
        Index("ix_ai_usage_events_created_at", "created_at"),
    )

    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    job_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    operation: Mapped[str] = mapped_column(String(50), nullable=False)
    estimated_cost_usd: Mapped[Decimal] = mapped_column(Numeric(10, 4), nullable=False)
