"""Stylist chat endpoints, including the live event stream of a turn."""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import Iterator
from typing import Any, Literal

from fastapi import APIRouter, Header, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from mylo_api.auth.deps import Auth, DbSession
from mylo_api.core.errors import not_found
from mylo_api.models.job import ProcessingJob
from mylo_api.models.styling import StylingEvent
from mylo_api.stylist import chat, outfits
from mylo_api.stylist.pipeline import message_out

router = APIRouter(tags=["stylist"])
STREAM_SECONDS = 150  # a turn takes 5-30 s; the client reconnects if needed
POLL_SECONDS = 0.25


class TextIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=1000)


class ActionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["accept", "another_look", "reject"]


class SwapIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slot: Literal["top", "bottom", "one_piece", "outer", "shoes", "bag", "accessory"]
    item_id: uuid.UUID


@router.get("/stylist/sessions")
def list_sessions(auth: Auth, db: DbSession) -> list[dict[str, Any]]:
    return [
        {"id": str(s.id), "title": s.title, "updated_at": s.updated_at.isoformat()}
        for s in chat.sessions(db, auth.user.id)
    ]


@router.post("/stylist/sessions", status_code=201)
def new_session(auth: Auth, db: DbSession) -> dict[str, Any]:
    s = chat.create_session(db, auth.user.id)
    db.commit()
    return chat.view(db, s)


@router.get("/stylist/sessions/{session_id}")
def get_session(session_id: uuid.UUID, auth: Auth, db: DbSession) -> dict[str, Any]:
    """The whole conversation, with live outfit cards, and the turn still
    running (if any) so the page can follow it after a refresh."""
    return chat.view(db, chat.get_session(db, auth.user.id, session_id))


@router.post("/stylist/sessions/{session_id}/messages", status_code=202)
def send(session_id: uuid.UUID, body: TextIn, auth: Auth, db: DbSession) -> dict[str, Any]:
    s = chat.get_session(db, auth.user.id, session_id)
    msg, job = chat.post_message(db, s, body.text.strip())
    db.commit()
    return {"message": message_out(msg), "turn_id": str(job.id)}


@router.post("/stylist/sessions/{session_id}/actions", status_code=202)
def act(session_id: uuid.UUID, body: ActionIn, auth: Auth, db: DbSession) -> dict[str, Any]:
    s = chat.get_session(db, auth.user.id, session_id)
    msg, job = chat.post_action(db, s, body.type)
    db.commit()
    return {"message": message_out(msg), "turn_id": str(job.id)}


def _events(db: Session, user_id: uuid.UUID, turn_id: uuid.UUID, after: int) -> list[StylingEvent]:
    return list(
        db.scalars(
            select(StylingEvent)
            .where(
                StylingEvent.job_id == turn_id,
                StylingEvent.user_id == user_id,
                StylingEvent.id > after,
            )
            .order_by(StylingEvent.id)
        )
    )


def _own_turn(db: Session, user_id: uuid.UUID, turn_id: uuid.UUID) -> ProcessingJob:
    job = db.scalar(
        select(ProcessingJob).where(
            ProcessingJob.id == turn_id,
            ProcessingJob.user_id == user_id,
            ProcessingJob.kind == chat.KIND,
        )
    )
    if job is None:
        raise not_found("Turn")
    return job


def _event_json(e: StylingEvent) -> dict[str, Any]:
    return {"id": e.id, "type": e.type, "data": e.data}


@router.get("/stylist/turns/{turn_id}/events")
def turn_events(
    turn_id: uuid.UUID,
    request: Request,
    auth: Auth,
    db: DbSession,
    after: int = Query(default=0, ge=0),
    last_event_id: str | None = Header(default=None),
    stream: bool = Query(default=True),
) -> Any:
    """Server-Sent Events: status (for the mascot), text deltas, the final
    message, done. Resumable: reconnect with `Last-Event-ID` (or `after`).
    `stream=false` returns the events so far as JSON (polling fallback)."""
    user_id = auth.user.id
    _own_turn(db, user_id, turn_id)
    if last_event_id and last_event_id.isdigit():
        after = max(after, int(last_event_id))
    if not stream:
        return [_event_json(e) for e in _events(db, user_id, turn_id, after)]
    engine = db.get_bind()

    def gen() -> Iterator[str]:
        last, started, beat = after, time.monotonic(), time.monotonic()
        yield "retry: 1500\n\n"
        while time.monotonic() - started < STREAM_SECONDS:
            with Session(engine) as s:
                events = _events(s, user_id, turn_id, last)
                job = s.get(ProcessingJob, turn_id)
                finished = job is None or job.status in ("COMPLETED", "FAILED")
            for e in events:
                last = e.id
                data = json.dumps(e.data or {}, ensure_ascii=False)
                yield f"id: {e.id}\nevent: {e.type}\ndata: {data}\n\n"
                if e.type == "done":
                    return
            if finished and not events:
                yield "event: done\ndata: {}\n\n"
                return
            if time.monotonic() - beat > 15:
                yield ": keep-alive\n\n"
                beat = time.monotonic()
            time.sleep(POLL_SECONDS)

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
    )


@router.get("/stylist/outfits/{outfit_id}/swap-options")
def options(
    outfit_id: uuid.UUID, auth: Auth, db: DbSession, slot: str = Query(...)
) -> list[dict[str, Any]]:
    return chat.swap_options(db, auth.user.id, outfit_id, slot)


@router.post("/stylist/outfits/{outfit_id}/swap")
def do_swap(outfit_id: uuid.UUID, body: SwapIn, auth: Auth, db: DbSession) -> dict[str, Any]:
    msg, new = chat.swap(db, auth.user.id, outfit_id, body.slot, str(body.item_id))
    db.commit()
    out = {"outfit": outfits.view(db, new), "message": message_out(msg) if msg else None}
    if out["message"]:
        out["message"]["outfit"] = out["outfit"]
    return out
