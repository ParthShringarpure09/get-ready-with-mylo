"""reconstruction jobs

Phase 3b (approved 2026-11-29): background jobs that generate a clean
product image for a confirmed garment.

- processing_jobs.payload (JSONB, nullable): job-specific input.
- processing_jobs.kind CHECK now also allows 'GARMENT_RECONSTRUCTION'.

Generated images are stored as garment_assets with asset_type 'PROCESSED'
(no schema change). Change record: docs/architecture/garment-capture.md.

Revision ID: b5e7c9d1f3a2
Revises: 8d3f1b6a2c47
Create Date: 2026-11-29 14:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "b5e7c9d1f3a2"
down_revision: str | Sequence[str] | None = "8d3f1b6a2c47"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CK = "ck_processing_jobs_kind_valid"


def upgrade() -> None:
    op.add_column(
        "processing_jobs",
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        schema="app",
    )
    op.drop_constraint(op.f(CK), "processing_jobs", schema="app", type_="check")
    op.create_check_constraint(
        op.f(CK),
        "processing_jobs",
        "kind IN ('GARMENT_PHOTO_ANALYSIS', 'GARMENT_RECONSTRUCTION')",
        schema="app",
    )


def downgrade() -> None:
    # Reconstruction jobs can't exist under the old CHECK; remove them first.
    op.execute("DELETE FROM app.processing_jobs WHERE kind = 'GARMENT_RECONSTRUCTION'")
    op.drop_constraint(op.f(CK), "processing_jobs", schema="app", type_="check")
    op.create_check_constraint(
        op.f(CK), "processing_jobs", "kind IN ('GARMENT_PHOTO_ANALYSIS')", schema="app"
    )
    op.drop_column("processing_jobs", "payload", schema="app")
