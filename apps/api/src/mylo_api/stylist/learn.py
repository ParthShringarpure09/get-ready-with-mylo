"""What Mylo learns from what you do with outfits.

Signals (feedback events): SAVED +1, WORN +2, SELECTED (picked in a swap)
+1, SWAPPED (swapped out) -0.5, DISLIKED -1. SKIPPED and ANOTHER_LOOK are
neutral: asking for another look isn't a dislike. Each signal counts for
every colour family in that outfit (or, for swaps, that garment).

Results are stored as INFERRED preferences with a confidence that grows
with evidence, kept apart from the user's own rules (USER_STATED). They only
nudge the brief and retrieval; they never override a stated rule.
"""

from __future__ import annotations

import uuid
from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from mylo_api.models.feedback import FeedbackEvent
from mylo_api.models.outfit import Outfit
from mylo_api.stylist import rules
from mylo_api.stylist.garments import wardrobe

WEIGHTS = {"SAVED": 1.0, "WORN": 2.0, "SELECTED": 1.0, "SWAPPED": -0.5, "DISLIKED": -1.0}
MIN_EVIDENCE = 2.0  # don't infer anything from a single save


def update(db: Session, user_id: uuid.UUID) -> dict[str, float]:
    """Recompute colour preferences from all feedback. Returns scores."""
    owned = {str(g.id): g for g in wardrobe(db, user_id)}
    rows = db.execute(
        select(FeedbackEvent.event_type, FeedbackEvent.reason, Outfit.details)
        .join(Outfit, Outfit.id == FeedbackEvent.outfit_id)
        .where(FeedbackEvent.user_id == user_id)
    ).all()
    score: dict[str, float] = defaultdict(float)
    for event, reason, details in rows:
        w = WEIGHTS.get(event)
        if not w:
            continue
        if event in ("SELECTED", "SWAPPED") and reason:
            items = [reason]  # the garment id the swap was about
        else:
            items = [s["item_id"] for s in (details or {}).get("slots") or []]
        families = {f for i in items if (g := owned.get(i)) for f in g.families}
        for f in families:
            score[f] += w
    for family, s in score.items():
        if abs(s) >= MIN_EVIDENCE:
            confidence = abs(s) / (abs(s) + 4)
            rules.set_inferred(
                db, user_id, f"colour:{family}", "likes" if s > 0 else "dislikes", confidence
            )
    return dict(score)
