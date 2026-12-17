"""Stylist chat sessions: messages, turns (jobs), swaps.

The conversation lives in the database, so a refresh or another device
shows the same chat, and a turn still running when the page reloads can be
followed again from its last event.
"""

from __future__ import annotations

import contextlib
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from mylo_api.config import get_settings
from mylo_api.core import ai_budget
from mylo_api.core.errors import ApiError, not_found
from mylo_api.core.rate_limit import SlidingWindowLimiter
from mylo_api.jobs import queue
from mylo_api.models.job import ProcessingJob
from mylo_api.models.styling import StylingMessage, StylingSession
from mylo_api.stylist import garments, learn, outfits, rules
from mylo_api.stylist.pipeline import message_out, outfit_ids
from mylo_api.stylist.validate import Weather, blocked_reason, validate

KIND = "STYLING_TURN"
DAY = 24 * 60 * 60
turn_limiter = SlidingWindowLimiter()
ACTION_LABELS = {
    "another_look": "Another look",
    "reject": "Something different",
}


def get_session(db: Session, user_id: uuid.UUID, session_id: uuid.UUID) -> StylingSession:
    s = db.scalar(
        select(StylingSession).where(
            StylingSession.id == session_id, StylingSession.user_id == user_id
        )
    )
    if s is None:
        raise not_found("Chat")
    return s


def create_session(db: Session, user_id: uuid.UUID) -> StylingSession:
    s = StylingSession(user_id=user_id, state={})
    db.add(s)
    db.flush()
    return s


def sessions(db: Session, user_id: uuid.UUID, limit: int = 20) -> list[StylingSession]:
    return list(
        db.scalars(
            select(StylingSession)
            .where(StylingSession.user_id == user_id)
            .order_by(StylingSession.updated_at.desc())
            .limit(limit)
        )
    )


def running_turn(db: Session, session: StylingSession) -> ProcessingJob | None:
    return db.scalar(
        select(ProcessingJob)
        .where(
            ProcessingJob.user_id == session.user_id,
            ProcessingJob.kind == KIND,
            ProcessingJob.status.in_(("QUEUED", "PROCESSING")),
            ProcessingJob.payload["session_id"].astext == str(session.id),
        )
        .order_by(ProcessingJob.created_at.desc())
        .limit(1)
    )


def view(db: Session, session: StylingSession) -> dict[str, Any]:
    msgs = list(
        db.scalars(
            select(StylingMessage)
            .where(StylingMessage.session_id == session.id)
            .order_by(StylingMessage.created_at)
        )
    )
    out = []
    for m in msgs:
        item = message_out(m)
        ids = outfit_ids(m.payload)
        if ids:
            shown = []
            for oid in ids:
                with contextlib.suppress(ApiError):  # deleted since
                    shown.append(outfits.view(db, outfits.get(db, session.user_id, uuid.UUID(oid))))
            item["outfits"] = shown
            item["outfit"] = shown[0] if shown else None
        out.append(item)
    turn = running_turn(db, session)
    return {
        "id": str(session.id),
        "title": session.title,
        "updated_at": session.updated_at.isoformat(),
        "messages": out,
        "turn": {"id": str(turn.id), "status": turn.status} if turn else None,
    }


def _start_turn(db: Session, session: StylingSession, payload: dict[str, Any]) -> ProcessingJob:
    settings = get_settings()
    if running_turn(db, session) is not None:
        raise ApiError(409, "turn_running", "Mylo is still working on your last message.")
    if not turn_limiter.hit(str(session.user_id), settings.stylist_turns_per_user_per_day, DAY):
        raise ApiError(
            429, "stylist_limit", "That's a lot of looks for one day! Try again tomorrow."
        )
    if not ai_budget.reserve(db, operation=KIND, user_id=session.user_id, job_id=None):
        db.rollback()
        raise ApiError(503, "ai_paused", "Mylo is resting for now. Try again later.")
    job = queue.enqueue(
        db,
        user_id=session.user_id,
        upload_id=None,
        kind=KIND,
        payload={"session_id": str(session.id), **payload},
    )
    job.max_attempts = 1  # a turn has already spoken to the user: never re-run it
    db.flush()
    return job


def post_message(
    db: Session, session: StylingSession, text: str
) -> tuple[StylingMessage, ProcessingJob]:
    job_payload = {"text": text}
    msg = StylingMessage(user_id=session.user_id, session_id=session.id, role="user", content=text)
    db.add(msg)
    job = _start_turn(db, session, job_payload)
    if not session.title:
        session.title = text[:120]
    db.flush()
    return msg, job


def post_action(
    db: Session, session: StylingSession, action: str
) -> tuple[StylingMessage, ProcessingJob]:
    state = session.state or {}
    if not (state.get("outfit_ids") or state.get("outfit_id")):
        raise ApiError(409, "nothing_to_build", "Tell Mylo the occasion first.")
    msg = StylingMessage(
        user_id=session.user_id,
        session_id=session.id,
        role="user",
        content=ACTION_LABELS[action],
        payload={"action": action},
    )
    db.add(msg)
    job = _start_turn(db, session, {"action": {"type": action}})
    db.flush()
    return msg, job


# --- swap a garment (deterministic: no model call) -------------------------------


def _context(
    db: Session, user_id: uuid.UUID, outfit
) -> tuple[dict, rules.StyleRules, Weather | None, set[str]]:
    owned = {str(g.id): g for g in garments.wardrobe(db, user_id)}
    r = rules.load(db, user_id)
    session_id = (outfit.details or {}).get("session_id")
    excluded: set[str] = set()
    weather = None
    if session_id:
        s = db.get(StylingSession, uuid.UUID(session_id))
        if s and s.user_id == user_id:
            state = s.state or {}
            excluded = set(state.get("excluded") or [])
            f = (state.get("facts") or {}).get("forecast")
            if f:
                weather = Weather(
                    f.get("feels_like_c"), f.get("precip_probability"), f.get("precip_mm")
                )
            sr = state.get("session_rules") or {}
            if sr.get("max_heel_cm") is not None:
                r.max_heel_cm = sr["max_heel_cm"]
            if sr.get("cover_arms"):
                r.cover_arms = True
    return owned, r, weather, excluded


def swap_options(
    db: Session, user_id: uuid.UUID, outfit_id: uuid.UUID, slot: str
) -> list[dict[str, Any]]:
    """Garments that can replace this slot, best first; each one keeps the
    outfit valid."""
    outfit = outfits.get(db, user_id, outfit_id)
    owned, r, weather, excluded = _context(db, user_id, outfit)
    current = [
        {"slot": s["slot"], "item_id": s["item_id"]}
        for s in (outfit.details or {}).get("slots") or []
        if s["item_id"] in owned
    ]
    in_slot = [c["item_id"] for c in current if c["slot"] == slot]
    base = [c for c in current if c["item_id"] not in in_slot[:1]] if in_slot else current
    out = []
    for g in owned.values():
        if g.role != slot or str(g.id) in in_slot:
            continue
        if blocked_reason(g, r, excluded, set()):
            continue
        trial = [*base, {"slot": slot, "item_id": str(g.id)}]
        if validate(trial, owned, r, weather, excluded).ok:
            out.append(
                {"id": str(g.id), "title": g.title, "category": g.category, "colour": g.colour_name}
            )
    return out[:12]


def swap(
    db: Session, user_id: uuid.UUID, outfit_id: uuid.UUID, slot: str, item_id: str
) -> tuple[StylingMessage | None, Any]:
    outfit = outfits.get(db, user_id, outfit_id)
    owned, r, weather, excluded = _context(db, user_id, outfit)
    current = [
        {"slot": s["slot"], "item_id": s["item_id"]}
        for s in (outfit.details or {}).get("slots") or []
        if s["item_id"] in owned
    ]
    old = next((c["item_id"] for c in current if c["slot"] == slot), None)
    trial = [c for c in current if c["item_id"] != old] + [{"slot": slot, "item_id": item_id}]
    v = validate(trial, owned, r, weather, excluded)
    if not v.ok:
        raise ApiError(422, "swap_invalid", v.errors[0].message)
    details = {k: val for k, val in (outfit.details or {}).items() if k not in ("slots",)}
    details["notes"] = [w.message for w in v.warnings]
    details["gaps"] = [g for g in details.get("gaps") or [] if g.get("slot") != slot]
    new = outfits.create(
        db, user_id, [(t["slot"], owned[t["item_id"]]) for t in trial], details, outfit.context_id
    )
    if old:
        outfits.record(db, user_id, outfit.id, "SWAPPED", reason=old)
    outfits.record(db, user_id, new.id, "SELECTED", reason=item_id)
    if outfit.status == "GENERATED":
        outfit.status = "DISMISSED"
    learn.update(db, user_id)
    msg = None
    session_id = details.get("session_id")
    if session_id:
        s = db.get(StylingSession, uuid.UUID(session_id))
        if s and s.user_id == user_id:
            g = owned[item_id]
            msg = StylingMessage(
                user_id=user_id,
                session_id=s.id,
                role="mylo",
                content=f"Swapped in your {g.title.lower()}. Still works a treat ✨",
                payload={"outfit_id": str(new.id), "quick": ["Another look"]},
            )
            db.add(msg)
            state = dict(s.state or {})
            state["outfit_id"] = str(new.id)
            on_screen = [
                str(new.id) if x == str(outfit.id) else x for x in state.get("outfit_ids") or []
            ]
            state["outfit_ids"] = on_screen if str(new.id) in on_screen else [str(new.id)]
            state["shown"] = list(dict.fromkeys([*(state.get("shown") or []), item_id]))[-30:]
            s.state = state
    db.flush()
    return msg, new
