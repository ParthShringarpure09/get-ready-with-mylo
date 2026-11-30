"""ai_usage_events: allow the GUIDE_CHAT operation

The homepage guide chat (about Mylo itself, approved 2026-11-30) is a paid
model call, so it counts towards the monthly spending cap. Only the CHECK
constraint's list of operations changes; conversations are not stored.

Revision ID: a3c5e7f9b1d6
Revises: f7b3d5a9c1e4
Create Date: 2026-11-30 17:00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "a3c5e7f9b1d6"
down_revision: str | Sequence[str] | None = "f7b3d5a9c1e4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CK = "ck_ai_usage_events_operation_valid"
OLD = (
    "('GARMENT_PHOTO_ANALYSIS', 'GARMENT_RECONSTRUCTION', 'GARMENT_EMBEDDING', 'ASSISTANT_CHAT', "
    "'RECEIPT_READING')"
)
NEW = (
    "('GARMENT_PHOTO_ANALYSIS', 'GARMENT_RECONSTRUCTION', 'GARMENT_EMBEDDING', 'ASSISTANT_CHAT', "
    "'RECEIPT_READING', 'GUIDE_CHAT')"
)


def upgrade() -> None:
    op.drop_constraint(op.f(CK), "ai_usage_events", schema="app", type_="check")
    op.create_check_constraint(op.f(CK), "ai_usage_events", f"operation IN {NEW}", schema="app")


def downgrade() -> None:
    op.execute("DELETE FROM app.ai_usage_events WHERE operation = 'GUIDE_CHAT'")
    op.drop_constraint(op.f(CK), "ai_usage_events", schema="app", type_="check")
    op.create_check_constraint(op.f(CK), "ai_usage_events", f"operation IN {OLD}", schema="app")
