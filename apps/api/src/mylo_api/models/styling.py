"""Personal Stylist conversations: sessions, messages, styling briefs and the
progress events a styling turn streams to the browser.

Added under change control on 30 Nov 2026 (see
`docs/architecture/stylist.md`). Ownership is enforced in the database:
every child row carries `user_id` and a composite foreign key to its
parent's `(id, user_id)`, so a row can never point at another user's data.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from mylo_api.db.base import Base
from mylo_api.db.mixins import CreatedAtMixin, TimestampMixin, UUIDPrimaryKeyMixin

MESSAGE_ROLES = ("user", "mylo")
BRIEF_STATUSES = ("PROPOSED", "ACCEPTED", "SUPERSEDED")


class StylingSession(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One conversation on the Stylist page. Kept so a refresh (or another
    device) shows the same chat."""

    __tablename__ = "styling_sessions"
    __table_args__ = (UniqueConstraint("id", "user_id", name="uq_styling_sessions_id_user_id"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str | None] = mapped_column(String(120), nullable=True)
    # Where the conversation is: the request as understood so far, whether
    # Mylo has used his one question, the latest brief and outfit, garments
    # ruled out in this chat. Written only by the styling pipeline.
    state: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)


class StylingMessage(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """A chat message. Mylo's messages may carry a `payload`: the outfit card
    (by outfit id), a question's quick replies, gap notes, and so on."""

    __tablename__ = "styling_messages"
    __table_args__ = (
        ForeignKeyConstraint(
            ["session_id", "user_id"],
            ["styling_sessions.id", "styling_sessions.user_id"],
            ondelete="CASCADE",
            name="session_user",
        ),
        CheckConstraint(f"role IN {MESSAGE_ROLES}", name="role_valid"),
        Index("ix_styling_messages_session_created", "session_id", "created_at"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    session_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    role: Mapped[str] = mapped_column(String(10), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)


class StylingBrief(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """The structured plan Mylo writes before touching the wardrobe: vibe,
    palette, a target per slot, rules and extras, plus what the request was
    understood as and where each fact came from. Inspectable and versioned:
    a revision supersedes the previous brief, it never overwrites it."""

    __tablename__ = "styling_briefs"
    __table_args__ = (
        UniqueConstraint("id", "user_id", name="uq_styling_briefs_id_user_id"),
        ForeignKeyConstraint(
            ["session_id", "user_id"],
            ["styling_sessions.id", "styling_sessions.user_id"],
            ondelete="CASCADE",
            name="session_user",
        ),
        ForeignKeyConstraint(
            ["context_id", "user_id"],
            ["contexts.id", "contexts.user_id"],
            ondelete="SET NULL (context_id)",
            name="context_user",
        ),
        CheckConstraint(f"status IN {BRIEF_STATUSES}", name="status_valid"),
        CheckConstraint("version >= 1", name="version_positive"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    session_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    context_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    brief: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    # Model, prompt version, usage; never shown to the user.
    provenance: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)


class StylingEvent(Base):
    """Progress of one styling turn (a STYLING_TURN job), in order. The
    browser streams these and resumes from the last id it saw after a
    refresh. Short-lived: deleted a day after the turn."""

    __tablename__ = "styling_events"
    __table_args__ = (Index("ix_styling_events_job_id_id", "job_id", "id"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("processing_jobs.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    type: Mapped[str] = mapped_column(String(30), nullable=False)
    data: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
