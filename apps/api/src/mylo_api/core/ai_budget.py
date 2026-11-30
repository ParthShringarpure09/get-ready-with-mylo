"""Global monthly cap on estimated AI spend (all users together).

Per-user daily limits stop one account running up a bill; this stops the
whole service doing so (many accounts, a retry storm, a bug).

- `reserve()` is called by the worker just before a paid call. It records
  the call's estimated cost and returns False if that would pass the cap.
  A transaction-level advisory lock serialises check-and-insert across
  workers, so concurrent workers cannot overshoot together.
- `require_available()` is called when a user asks for paid work (upload,
  image regeneration), so they get an immediate answer instead of a job
  that waits.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from mylo_api.config import get_settings
from mylo_api.core.errors import ApiError
from mylo_api.models.ai_usage import AiUsageEvent

# Arbitrary constant: the advisory-lock key for the budget.
_LOCK_KEY = 7_303_011


def month_start(now: datetime | None = None) -> datetime:
    now = now or datetime.now(UTC)
    return now.astimezone(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def estimated_cost(operation: str) -> Decimal:
    s = get_settings()
    per_call = {
        "GARMENT_PHOTO_ANALYSIS": s.ai_cost_photo_analysis_usd,
        "GARMENT_RECONSTRUCTION": s.ai_cost_reconstruction_usd,
        "GARMENT_EMBEDDING": s.ai_cost_text_embedding_usd,
        "ASSISTANT_CHAT": s.ai_cost_assistant_message_usd,
        "RECEIPT_READING": s.ai_cost_receipt_reading_usd,
        "GUIDE_CHAT": s.ai_cost_guide_message_usd,
        "STYLING_TURN": s.ai_cost_styling_turn_usd,
    }.get(operation, 0.0)
    return Decimal(str(per_call)).quantize(Decimal("0.0001"))


def month_to_date(db: Session) -> Decimal:
    total = db.scalar(
        select(func.coalesce(func.sum(AiUsageEvent.estimated_cost_usd), 0)).where(
            AiUsageEvent.created_at >= month_start()
        )
    )
    return Decimal(total)


def cap() -> Decimal:
    return Decimal(str(get_settings().ai_monthly_budget_usd))


def is_exhausted(db: Session) -> bool:
    return month_to_date(db) >= cap()


def require_available(db: Session) -> None:
    if is_exhausted(db):
        raise ApiError(
            503,
            "ai_paused",
            "Garment analysis is paused for now. Try again later.",
        )


def reserve(
    db: Session, *, operation: str, user_id: uuid.UUID | None, job_id: uuid.UUID | None
) -> bool:
    """Record a paid call if it fits under the cap. The caller commits."""
    cost = estimated_cost(operation)
    if cost == 0:
        return True
    db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _LOCK_KEY})
    if month_to_date(db) + cost > cap():
        return False
    db.add(
        AiUsageEvent(user_id=user_id, job_id=job_id, operation=operation, estimated_cost_usd=cost)
    )
    db.flush()
    return True


def summary(db: Session) -> dict[str, str]:
    spent = month_to_date(db)
    return {
        "month_start": month_start().date().isoformat(),
        "estimated_spend_usd": f"{spent:.2f}",
        "cap_usd": f"{cap():.2f}",
    }
