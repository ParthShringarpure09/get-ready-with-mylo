"""Shared column mixins.

Per the approved database design (`docs/architecture/database-design.md`
§7.1), UUID primary keys use a single, consistent *application-side*
generation strategy (a Python-level default, not a database `server_default`)
so every model is generated the same way.
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import DateTime
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column


def _utcnow() -> datetime:
    return datetime.now(UTC)


class UUIDPrimaryKeyMixin:
    """A UUID primary key, generated application-side via `uuid.uuid4`."""

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )


class CreatedAtMixin:
    """A single, immutable `created_at` timestamp."""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )


class TimestampMixin(CreatedAtMixin):
    """`created_at` plus a `updated_at` timestamp refreshed on every update."""

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )
