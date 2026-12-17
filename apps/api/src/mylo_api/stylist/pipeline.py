"""One styling turn, run as a STYLING_TURN job in the worker.

Mylo is an agent: he reads the chat, then uses tools (style rules, the
wardrobe, the venue and weather, saved looks, the outfit checker) as often
as he needs before answering with up to three looks. Every tool call shows
a status line in the chat while he works.

Nothing reaches the user unless it passed the deterministic validator here,
on the server: every garment is an id from this user's wardrobe, every look
is complete and keeps the user's rules and the weather. A look that fails
is sent back to him once to fix, then dropped.
"""

from __future__ import annotations

import logging
import re
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from mylo_api.config import get_settings
from mylo_api.core.errors import ApiError
from mylo_api.intelligence.embeddings import TextEmbedder
from mylo_api.jobs import queue
from mylo_api.models.context import Context
from mylo_api.models.job import ProcessingJob
from mylo_api.models.outfit import Outfit
from mylo_api.models.styling import StylingEvent, StylingMessage, StylingSession
from mylo_api.stylist import garments as wardrobe_facts
from mylo_api.stylist import learn, outfits, rules
from mylo_api.stylist.lookups import Places, WeatherService
from mylo_api.stylist.model import StylistAgent, StylistModelError
from mylo_api.stylist.prompts import PROMPT_VERSION
from mylo_api.stylist.schemas import AgentAnswer
from mylo_api.stylist.tools import ToolBox, definitions

log = logging.getLogger(__name__)
HISTORY = 14
MAX_LOOKS = 3
QUICK = ["Another look", "More casual", "Dressier"]
# Actions from buttons, as Mylo reads them.
ACTION_TEXT = {
    "another_look": "Show me different looks for the same occasion (avoid the pieces you've "
    "already shown where you can).",
    "reject": "I don't like these. Show me something quite different.",
}
EMOJI = re.compile("[\U0001f300-\U0001faff\u2600-\u27bf\u2728]\ufe0f?")


@dataclass
class StylistProviders:
    model: StylistAgent
    places: Places | None = None
    weather: WeatherService | None = None
    text_embedder: TextEmbedder | None = None


# --- progress events ---------------------------------------------------------


class Emitter:
    """Writes a turn's events in their own short transactions, so the browser
    sees them while the turn is still running. Text deltas are batched."""

    def __init__(self, engine: Engine, job: ProcessingJob) -> None:
        self.engine = engine
        self.job_id, self.user_id = job.id, job.user_id
        self._buf = ""
        self._last = time.monotonic()

    def _write(self, type_: str, data: dict[str, Any] | None) -> None:
        with Session(self.engine) as s:
            s.add(
                StylingEvent(
                    job_id=self.job_id,
                    user_id=self.user_id,
                    type=type_,
                    data=data,
                    created_at=datetime.now(UTC),
                )
            )
            s.commit()

    def flush(self) -> None:
        if self._buf:
            self._write("delta", {"text": self._buf})
            self._buf = ""
        self._last = time.monotonic()

    def status(self, state: str, line: str | None = None) -> None:
        self.flush()
        self._write("status", {"state": state, "line": line})

    def delta(self, text: str) -> None:
        self._buf += text
        if len(self._buf) >= 60 or time.monotonic() - self._last > 0.15:
            self.flush()

    def message(self, msg: StylingMessage) -> None:
        self.flush()
        self._write("message", message_out(msg))

    def done(self) -> None:
        self.flush()
        self._write("done", None)


def message_out(m: StylingMessage) -> dict[str, Any]:
    return {
        "id": str(m.id),
        "role": m.role,
        "content": m.content,
        "payload": m.payload,
        "created_at": m.created_at.isoformat(),
    }


def outfit_ids(payload: dict[str, Any] | None) -> list[str]:
    """The looks a message shows (new messages list several; older ones one)."""
    p = payload or {}
    ids = p.get("outfit_ids")
    if isinstance(ids, list):
        return [str(i) for i in ids]
    return [str(p["outfit_id"])] if p.get("outfit_id") else []


# --- the turn ----------------------------------------------------------------


class Turn:
    def __init__(
        self,
        db: Session,
        session: StylingSession,
        providers: StylistProviders,
        emit: Emitter,
    ) -> None:
        self.db, self.session, self.p, self.emit = db, session, providers, emit
        self.user_id = session.user_id
        self.state: dict[str, Any] = dict(session.state or {})
        self.settings = get_settings()
        self.now = datetime.now(ZoneInfo(self.settings.stylist_timezone))
        style_rules = rules.load(db, self.user_id)
        sr = self.state.get("session_rules") or {}  # stated in this chat, not saved yet
        if sr.get("max_heel_cm") is not None:
            style_rules.max_heel_cm = sr["max_heel_cm"]
        if sr.get("cover_arms"):
            style_rules.cover_arms = True
        if sr.get("avoid_colours"):
            style_rules.avoid_colours = sorted(
                set(style_rules.avoid_colours) | set(sr["avoid_colours"])
            )
        self.box = ToolBox(
            db=db,
            user_id=self.user_id,
            owned=wardrobe_facts.wardrobe(db, self.user_id),
            style_rules=style_rules,
            state=self.state,
            now=self.now,
            status=emit.status,
            places=providers.places,
            weather_service=providers.weather,
            embedder=providers.text_embedder,
            lookups_enabled=self.settings.stylist_lookups_enabled,
        )

    # entry point -----------------------------------------------------------

    def run(self, payload: dict[str, Any]) -> None:
        action = (payload.get("action") or {}).get("type")
        if action:
            self._feedback(action)
        self.emit.status("researching", None)
        answer = self.p.model.run(
            context=self.context(action),
            history=self.history(),
            tools=definitions(),
            run_tool=self.box.run,
            review=self.review,
        )
        self.show(answer)
        self.session.state = self.state
        self.session.updated_at = datetime.now(UTC)

    def _feedback(self, action: str) -> None:
        """'Another look' is neutral; 'Something different' is a dislike."""
        if action not in ACTION_TEXT:
            raise ValueError(f"unknown action {action!r}")
        for oid in self.state.get("outfit_ids") or []:
            outfits.record(
                self.db,
                self.user_id,
                uuid.UUID(oid),
                "DISLIKED" if action == "reject" else "ANOTHER_LOOK",
            )
        if action == "reject":
            learn.update(self.db, self.user_id)

    # what the agent sees ---------------------------------------------------

    def _looks(self, ids: list[str]) -> list[dict[str, Any]]:
        out = []
        for oid in ids:
            try:
                v = outfits.view(self.db, outfits.get(self.db, self.user_id, uuid.UUID(oid)))
            except (ApiError, ValueError):
                continue
            out.append(
                {
                    "name": v.get("look_name") or v.get("occasion"),
                    "items": [
                        {"id": s["item_id"], "title": s["title"], "slot": s["slot"]}
                        for s in v["slots"]
                        if not s["missing"]
                    ],
                }
            )
        return out

    def context(self, action: str | None) -> dict[str, Any]:
        facts = self.state.get("facts") or {}
        wearable = sum(1 for g in self.box.owned if g.role and self.box.usable(g) is None)
        ctx: dict[str, Any] = {
            "now": self.now.strftime("%A %d %B %Y, %H:%M"),
            "timezone": self.settings.stylist_timezone,
            "wearable_garments": wearable,
            "occasion_so_far": self.state.get("occasion"),
            "place_so_far": (facts.get("place") or {}).get("name"),
            "forecast_so_far": facts.get("forecast_line"),
            "forecast_for": facts.get("when"),
            "looks_on_screen": self._looks(self.state.get("outfit_ids") or []),
            "questions_already_asked_for": self.state.get("asked") or [],
        }
        if action:
            ctx["button_pressed"] = ACTION_TEXT[action]
        return ctx

    def history(self) -> list[dict[str, str]]:
        rows = list(
            self.db.scalars(
                select(StylingMessage)
                .where(StylingMessage.session_id == self.session.id)
                .order_by(StylingMessage.created_at.desc())
                .limit(HISTORY)
            )
        )
        out = []
        for m in reversed(rows):
            content = m.content[:1200]
            if m.role == "mylo":
                looks = self._looks(outfit_ids(m.payload))
                if looks:
                    names = "; ".join(
                        f"{i}. {lk['name'] or 'Look'}: "
                        + ", ".join(x["title"] for x in lk["items"])
                        for i, lk in enumerate(looks, 1)
                    )
                    content += f"\n[Looks shown: {names}]"
            out.append({"role": m.role, "content": content})
        return out

    # the server's word -----------------------------------------------------

    def _clean(self, ids: list[str]) -> list[str]:
        return list(dict.fromkeys(str(i).strip() for i in ids if str(i).strip()))

    def review(self, answer: AgentAnswer) -> str | None:
        """Problems the agent must fix before anything is shown, or None."""
        problems = []
        seen: set[frozenset[str]] = set()
        if len(answer.looks) > MAX_LOOKS:
            problems.append(f"Give at most {MAX_LOOKS} looks.")
        for i, look in enumerate(answer.looks[:MAX_LOOKS], 1):
            ids = self._clean(look.item_ids)
            v = self.box.validate(ids)
            if not v.ok:
                problems.append(
                    f'Look {i} "{look.name}": ' + "; ".join(e.message for e in v.errors)
                )
            elif frozenset(ids) in seen:
                problems.append(f'Look {i} "{look.name}" repeats an earlier look.')
            seen.add(frozenset(ids))
        if not problems:
            return None
        return (
            "Your answer can't be shown yet. Fix these with your tools (search_wardrobe, "
            "check_outfit), or leave the look out, then answer again: " + " | ".join(problems)
        )

    def _feasible(self) -> bool:
        roles = {g.role for g in self.box.owned if g.role and self.box.usable(g) is None}
        return "one_piece" in roles or {"top", "bottom"} <= roles

    def show(self, answer: AgentAnswer) -> None:
        facts = self.state.get("facts") or {}
        occasion = (answer.occasion or self.state.get("occasion") or "").strip()[:100] or None
        if occasion:
            self.state["occasion"] = occasion
        context_id = self.state.get("context_id")
        if context_id and occasion:
            ctx = self.db.get(Context, uuid.UUID(context_id))
            if ctx is not None and ctx.user_id == self.user_id:
                ctx.occasion = occasion

        valid: list[tuple[list[str], Any, Any]] = []
        for look in answer.looks[:MAX_LOOKS]:
            ids = self._clean(look.item_ids)
            v = self.box.validate(ids)
            if not v.ok or any(frozenset(ids) == frozenset(x[0]) for x in valid):
                log.info("look dropped", extra={"codes": [e.code for e in v.errors]})
                continue
            valid.append((ids, look, v))

        created: list[Outfit] = []
        for ids, look, v in valid:
            by_id = self.box.by_id
            chosen = [(by_id[i].role, by_id[i]) for i in ids]
            gaps = []
            for s in look.stand_ins[:4]:
                used = by_id.get(s.used_item_id or "") if (s.used_item_id or "") in ids else None
                gaps.append(
                    {
                        "slot": used.role if used else "top",
                        "wanted": s.wanted[:80],
                        "used_instead": str(used.id) if used else None,
                        "used_title": used.title if used else None,
                        "outcome": "not_owned",
                        "blocked_title": None,
                        "blocked_detail": None,
                    }
                )
            outfit = outfits.create(
                self.db,
                self.user_id,
                chosen,
                {
                    "occasion": occasion,
                    "look_name": look.name.strip()[:80] or None,
                    "explanation": look.why.strip()[:400],
                    "tips": [t.strip()[:200] for t in look.tips if t.strip()][:4],
                    "gaps": gaps,
                    "worth_adding": [w[:80] for w in answer.worth_adding][:2],
                    "notes": [w.message for w in v.warnings],
                    "visualisation": look.how_to_wear.model_dump(),
                    "session_id": str(self.session.id),
                    "weather": facts.get("forecast_line"),
                    "provenance": {
                        "prompt": PROMPT_VERSION,
                        "model": getattr(self.p.model, "name", "unknown"),
                    },
                },
                context_id=uuid.UUID(context_id) if context_id else None,
            )
            created.append(outfit)

        text = answer.message.strip()
        if answer.looks and not created:
            text = (
                "I couldn't make a look that keeps all your rules from what's wearable right "
                "now. Tell me a bit more, or add a few pieces on the Wardrobe page."
            )
        if answer.tone == "serious":
            text = EMOJI.sub("", text).replace("  ", " ")
        text = text or "Right, let's see…"

        body: dict[str, Any] = {}
        if created:
            ids = [str(o.id) for o in created]
            body.update(outfit_ids=ids, outfit_id=ids[0], quick=QUICK)
            self.state["outfit_ids"] = ids
            self.state["outfit_id"] = ids[0]
            shown = [s["item_id"] for o in created for s in (o.details or {}).get("slots") or []]
            self.state["shown"] = list(dict.fromkeys([*(self.state.get("shown") or []), *shown]))[
                -40:
            ]
            self.emit.status(
                "reveal", "Here are your looks ✨" if len(created) > 1 else "Here's your look ✨"
            )
        elif not self._feasible():
            body["link"] = {"href": "/wardrobe", "label": "Add clothes to your wardrobe"}
        if answer.question:
            body["question"] = True
            self.state["asked"] = list(
                dict.fromkeys([*(self.state.get("asked") or []), occasion or "general"])
            )[-10:]
        if self.box.rule_offer:
            body["rule_offer"] = self.box.rule_offer
        if answer.saved_outfit_id:
            try:
                o = self.db.get(Outfit, uuid.UUID(answer.saved_outfit_id))
            except ValueError:
                o = None
            if o and o.user_id == self.user_id and o.status == "SAVED":
                body["saved_hint"] = {"id": str(o.id), "name": o.name}

        msg = StylingMessage(
            user_id=self.user_id,
            session_id=self.session.id,
            role="mylo",
            content=text[:4000],
            payload=body or None,
        )
        self.db.add(msg)
        self.db.flush()
        self.state["spoke"] = True
        self.emit.message(msg)


# --- job handler -------------------------------------------------------------


def run(db: Session, job: ProcessingJob, providers: StylistProviders | None) -> None:
    emit = Emitter(db.get_bind(), job)
    session = db.scalar(
        select(StylingSession).where(
            StylingSession.id == uuid.UUID(job.payload["session_id"]),
            StylingSession.user_id == job.user_id,
        )
    )
    if session is None or providers is None or job.attempts > job.max_attempts:
        why = "Session gone." if session is None else "Stylist not configured on this worker."
        emit.status("oops", None)
        emit.done()
        queue.mark_failed(db, job, why)
        return
    model = providers.model
    try:
        Turn(db, session, providers, emit).run(job.payload)
        queue.mark_completed(
            db, job, {"usage": getattr(model, "usage", None) and model.usage.calls}
        )
        db.commit()
        emit.done()
    except Exception as exc:  # noqa: BLE001 - the user always gets an answer
        db.rollback()
        safe = str(exc) if isinstance(exc, StylistModelError) else type(exc).__name__
        log.exception("styling turn failed", extra={"error": safe})
        emit.status("oops", "Give me a sec…")
        session = db.get(StylingSession, session.id)
        msg = StylingMessage(
            user_id=job.user_id,
            session_id=session.id,
            role="mylo",
            content="Sorry, I tripped over my measuring tape there. Could you say that again?",
            payload={"error": True},
        )
        db.add(msg)
        db.flush()
        emit.message(msg)
        job = db.get(ProcessingJob, job.id)
        queue.mark_failed(db, job, f"Styling turn failed: {safe}"[:300])
        emit.done()
    finally:
        if getattr(model, "usage", None) is not None:
            model.usage.calls = []  # one worker serves many turns


def cleanup_events(db: Session, older_than_hours: int = 24) -> int:
    cutoff = datetime.now(UTC) - timedelta(hours=older_than_hours)
    n = db.execute(delete(StylingEvent).where(StylingEvent.created_at < cutoff)).rowcount
    db.commit()
    return n or 0
