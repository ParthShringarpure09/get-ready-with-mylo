"""ai_usage_events: ledger for the global monthly AI spending cap

Production hardening (step 1, approved 2026-11-29). Change record:
docs/architecture/operations.md. New operational table; no existing table
changes.

- One row per paid AI call, written before the call (a reservation).
- `user_id` -> users ON DELETE SET NULL: spend survives account deletion,
  without the personal link.
- `job_id` deliberately has no foreign key (the job is deleted with its user).

Revision ID: d2f6a8c0e4b3
Revises: c8a4e2f6b9d1
Create Date: 2026-11-29 16:30:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d2f6a8c0e4b3"
down_revision: str | Sequence[str] | None = "c8a4e2f6b9d1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "ai_usage_events",
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("job_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("operation", sa.String(length=50), nullable=False),
        sa.Column("estimated_cost_usd", sa.Numeric(10, 4), nullable=False),
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "operation IN ('GARMENT_PHOTO_ANALYSIS', 'GARMENT_RECONSTRUCTION', "
            "'GARMENT_EMBEDDING')",
            name=op.f("ck_ai_usage_events_operation_valid"),
        ),
        sa.CheckConstraint(
            "estimated_cost_usd >= 0", name=op.f("ck_ai_usage_events_cost_non_negative")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["app.users.id"],
            name=op.f("fk_ai_usage_events_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_usage_events")),
        schema="app",
    )
    op.create_index(
        "ix_ai_usage_events_created_at", "ai_usage_events", ["created_at"], schema="app"
    )
    op.create_index(
        op.f("ix_ai_usage_events_user_id"), "ai_usage_events", ["user_id"], schema="app"
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_ai_usage_events_user_id"), table_name="ai_usage_events", schema="app")
    op.drop_index("ix_ai_usage_events_created_at", table_name="ai_usage_events", schema="app")
    op.drop_table("ai_usage_events", schema="app")
