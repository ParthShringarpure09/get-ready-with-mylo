"""embedding vectors and embedding jobs

Phase 3c (approved 2026-11-29: SigLIP 2 base 768-d image, OpenAI
text-embedding-3-small 1536-d text). Change record: docs/architecture/search.md.

- embeddings: add `embedding app.vector` (no fixed dimension), `dimensions`,
  `source_checksum`; CHECK that the stored vector has `dimensions` values.
  Any existing rows (there should be none: the column did not exist) are
  removed first, since they cannot satisfy NOT NULL.
- processing_jobs: `upload_id` becomes nullable (garments typed in by hand
  have no photo); `kind` CHECK also allows 'GARMENT_EMBEDDING'.

Revision ID: c8a4e2f6b9d1
Revises: b5e7c9d1f3a2
Create Date: 2026-11-29 14:30:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c8a4e2f6b9d1"
down_revision: str | Sequence[str] | None = "b5e7c9d1f3a2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

KIND_CK = "ck_processing_jobs_kind_valid"
DIM_CK = "ck_embeddings_dimensions_match"


def upgrade() -> None:
    op.execute("DELETE FROM app.embeddings")
    op.execute("ALTER TABLE app.embeddings ADD COLUMN embedding app.vector NOT NULL")
    op.add_column("embeddings", sa.Column("dimensions", sa.Integer(), nullable=False), schema="app")
    op.add_column(
        "embeddings",
        sa.Column("source_checksum", sa.String(length=64), nullable=False),
        schema="app",
    )
    op.create_check_constraint(
        op.f(DIM_CK),
        "embeddings",
        "dimensions > 0 AND app.vector_dims(embedding) = dimensions",
        schema="app",
    )

    op.alter_column("processing_jobs", "upload_id", nullable=True, schema="app")
    op.drop_constraint(op.f(KIND_CK), "processing_jobs", schema="app", type_="check")
    op.create_check_constraint(
        op.f(KIND_CK),
        "processing_jobs",
        "kind IN ('GARMENT_PHOTO_ANALYSIS', 'GARMENT_RECONSTRUCTION', 'GARMENT_EMBEDDING')",
        schema="app",
    )


def downgrade() -> None:
    op.execute("DELETE FROM app.processing_jobs WHERE kind = 'GARMENT_EMBEDDING'")
    op.drop_constraint(op.f(KIND_CK), "processing_jobs", schema="app", type_="check")
    op.create_check_constraint(
        op.f(KIND_CK),
        "processing_jobs",
        "kind IN ('GARMENT_PHOTO_ANALYSIS', 'GARMENT_RECONSTRUCTION')",
        schema="app",
    )
    # Jobs without an upload can't exist under NOT NULL.
    op.execute("DELETE FROM app.processing_jobs WHERE upload_id IS NULL")
    op.alter_column("processing_jobs", "upload_id", nullable=False, schema="app")

    op.drop_constraint(op.f(DIM_CK), "embeddings", schema="app", type_="check")
    op.drop_column("embeddings", "source_checksum", schema="app")
    op.drop_column("embeddings", "dimensions", schema="app")
    op.drop_column("embeddings", "embedding", schema="app")
