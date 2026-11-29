"""ai_usage_events: allow the ASSISTANT_CHAT operation

Wardrobe assistant (approved 2026-11-29). Change record:
docs/architecture/assistant.md. Only the CHECK constraint's list of
operations changes; no new tables (conversations are not stored in v1).

Revision ID: e5a1c3f7b9d2
Revises: d2f6a8c0e4b3
Create Date: 2026-11-29 20:40:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "e5a1c3f7b9d2"
down_revision: str | Sequence[str] | None = "d2f6a8c0e4b3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CK = "ck_ai_usage_events_operation_valid"
OLD = "('GARMENT_PHOTO_ANALYSIS', 'GARMENT_RECONSTRUCTION', 'GARMENT_EMBEDDING')"
NEW = "('GARMENT_PHOTO_ANALYSIS', 'GARMENT_RECONSTRUCTION', 'GARMENT_EMBEDDING', 'ASSISTANT_CHAT')"


def upgrade() -> None:
    op.drop_constraint(op.f(CK), "ai_usage_events", schema="app", type_="check")
    op.create_check_constraint(op.f(CK), "ai_usage_events", f"operation IN {NEW}", schema="app")


def downgrade() -> None:
    op.execute("DELETE FROM app.ai_usage_events WHERE operation = 'ASSISTANT_CHAT'")
    op.drop_constraint(op.f(CK), "ai_usage_events", schema="app", type_="check")
    op.create_check_constraint(op.f(CK), "ai_usage_events", f"operation IN {OLD}", schema="app")
