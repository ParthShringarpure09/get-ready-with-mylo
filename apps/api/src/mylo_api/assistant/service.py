"""One turn of the wardrobe assistant.

Conversations are not stored (v1): the browser sends the recent messages
with each request. For follow-ups ("is the second one clean?") the browser
also sends the ids of garments shown earlier; those are re-checked against
the user's own wardrobe before the model sees their titles.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from mylo_api.assistant import tools
from mylo_api.assistant.model import AssistantError, AssistantModel, describe_call
from mylo_api.config import get_settings
from mylo_api.core import ai_budget
from mylo_api.core.errors import ApiError
from mylo_api.core.rate_limit import SlidingWindowLimiter
from mylo_api.intelligence.embeddings import TextEmbedder
from mylo_api.models.wardrobe import WardrobeItem

log = logging.getLogger(__name__)

OPERATION = "ASSISTANT_CHAT"
MAX_SHOWN = 8
DAY = 24 * 60 * 60

# Per process, like login throttling; good enough until there are several
# API processes (then move to the database, see operations.md).
message_limiter = SlidingWindowLimiter()


@dataclass
class Turn:
    reply: str
    garments: list[WardrobeItem]
    model: str
    # Garments Mylo asked to remove: shown with Remove / Keep, deleted only
    # when the user taps Remove (through the normal delete endpoint).
    pending_removal: list[WardrobeItem]
    wardrobe_changed: bool


def _owned(db: Session, user_id: uuid.UUID, ids: list[str]) -> list[WardrobeItem]:
    wanted: list[uuid.UUID] = []
    for raw in ids:
        try:
            wanted.append(uuid.UUID(raw))
        except ValueError:
            continue
    if not wanted:
        return []
    found = {
        i.id: i
        for i in db.scalars(
            select(WardrobeItem).where(WardrobeItem.user_id == user_id, WardrobeItem.id.in_(wanted))
        )
    }
    return [found[i] for i in dict.fromkeys(wanted) if i in found]


def _history(db: Session, user_id: uuid.UUID, messages: list[Any]) -> list[dict[str, str]]:
    out = []
    for m in messages:
        content = m.content
        if m.role == "assistant" and m.garment_ids:
            shown = _owned(db, user_id, m.garment_ids[:MAX_SHOWN])
            if shown:
                listed = "; ".join(f"{i.title} (id {i.id})" for i in shown)
                content = f"{content}\n[Garments shown with this reply: {listed}]"
        out.append({"role": m.role, "content": content})
    return out


def chat(
    db: Session,
    user_id: uuid.UUID,
    messages: list[Any],
    model: AssistantModel,
    text_embedder: TextEmbedder | None,
) -> Turn:
    settings = get_settings()
    if not message_limiter.hit(str(user_id), settings.assistant_messages_per_user_per_day, DAY):
        raise ApiError(
            429, "assistant_limit", "You've reached today's message limit. Try again tomorrow."
        )
    if not ai_budget.reserve(db, operation=OPERATION, user_id=user_id, job_id=None):
        db.rollback()
        raise ApiError(503, "ai_paused", "The assistant is paused for now. Try again later.")
    db.commit()

    ctx = tools.ToolContext(db=db, user_id=user_id, text_embedder=text_embedder)
    calls: list[str] = []

    def run_tool(name: str, arguments: str) -> str:
        calls.append(describe_call(name, arguments))
        return tools.run(ctx, name, arguments)

    try:
        outcome = model.respond(
            history=_history(db, user_id, messages),
            tools=tools.definitions(db),
            run_tool=run_tool,
        )
    except AssistantError as exc:
        log.warning("assistant failed", extra={"error": str(exc), "tools": calls})
        raise ApiError(
            502, "assistant_unavailable", "The assistant isn't available right now. Try again."
        ) from exc

    # Only garments the tools returned this turn, and only the user's own.
    allowed = [i for i in outcome.garment_ids if i in ctx.seen_ids][:MAX_SHOWN]
    garments = _owned(db, user_id, allowed)
    log.info(
        "assistant turn",
        extra={
            "tools": calls,
            "shown": len(garments),
            "dropped_ids": len(outcome.garment_ids) - len(allowed),
            "model": outcome.model,
            **outcome.usage,
        },
    )
    pending = _owned(db, user_id, ctx.pending_removal)
    shown = [g for g in garments if str(g.id) not in set(ctx.pending_removal)]
    return Turn(
        reply=outcome.reply,
        garments=shown,
        model=outcome.model,
        pending_removal=pending,
        wardrobe_changed=ctx.changed,
    )
