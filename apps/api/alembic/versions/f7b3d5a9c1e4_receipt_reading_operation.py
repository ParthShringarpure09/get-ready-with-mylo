"""ai_usage_events: allow the RECEIPT_READING operation

Add garments from a receipt photo (approved 2026-11-29). Only the CHECK
constraint's list of operations changes; receipts themselves are not stored.

Revision ID: f7b3d5a9c1e4
Revises: e5a1c3f7b9d2
Create Date: 2026-11-29 23:00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "f7b3d5a9c1e4"
down_revision: str | Sequence[str] | None = "e5a1c3f7b9d2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CK = "ck_ai_usage_events_operation_valid"
OLD = "('GARMENT_PHOTO_ANALYSIS', 'GARMENT_RECONSTRUCTION', 'GARMENT_EMBEDDING', 'ASSISTANT_CHAT')"
NEW = (
    "('GARMENT_PHOTO_ANALYSIS', 'GARMENT_RECONSTRUCTION', 'GARMENT_EMBEDDING', 'ASSISTANT_CHAT', "
    "'RECEIPT_READING')"
)


def upgrade() -> None:
    op.drop_constraint(op.f(CK), "ai_usage_events", schema="app", type_="check")
    op.create_check_constraint(op.f(CK), "ai_usage_events", f"operation IN {NEW}", schema="app")


def downgrade() -> None:
    op.execute("DELETE FROM app.ai_usage_events WHERE operation = 'RECEIPT_READING'")
    op.drop_constraint(op.f(CK), "ai_usage_events", schema="app", type_="check")
    op.create_check_constraint(op.f(CK), "ai_usage_events", f"operation IN {OLD}", schema="app")
