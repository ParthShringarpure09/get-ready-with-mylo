"""One turn of the homepage guide chat.

Like the wardrobe assistant, conversations are not stored: the browser
sends the recent messages. Unlike it, nothing here reads the database apart
from the spending ledger: the guide only knows its knowledge file.
"""

from __future__ import annotations

import logging
import uuid

from sqlalchemy.orm import Session

from mylo_api.config import get_settings
from mylo_api.core import ai_budget
from mylo_api.core.errors import ApiError
from mylo_api.core.rate_limit import SlidingWindowLimiter
from mylo_api.guide.model import GuideError, GuideModel, GuideOutcome, Mode

log = logging.getLogger(__name__)

OPERATION = "GUIDE_CHAT"
DAY = 24 * 60 * 60

# Its own daily allowance: questions about Mylo don't use up wardrobe chat.
message_limiter = SlidingWindowLimiter()


def chat(
    db: Session, user_id: uuid.UUID, mode: Mode, history: list[dict[str, str]], model: GuideModel
) -> GuideOutcome:
    settings = get_settings()
    if not message_limiter.hit(str(user_id), settings.guide_messages_per_user_per_day, DAY):
        raise ApiError(
            429, "guide_limit", "You've reached today's limit for questions. Try again tomorrow."
        )
    if not ai_budget.reserve(db, operation=OPERATION, user_id=user_id, job_id=None):
        db.rollback()
        raise ApiError(503, "ai_paused", "Mylo is resting for now. Try again later.")
    db.commit()

    try:
        outcome = model.respond(mode=mode, history=history)
    except GuideError as exc:
        log.warning("guide failed", extra={"error": str(exc), "mode": mode})
        raise ApiError(
            502, "guide_unavailable", "Mylo isn't available right now. Try again."
        ) from exc
    log.info("guide turn", extra={"mode": mode, "model": outcome.model, **outcome.usage})
    return outcome
