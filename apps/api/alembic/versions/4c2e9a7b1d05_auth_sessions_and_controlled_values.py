"""auth sessions, controlled values, v1 category taxonomy

Phase 2 (approved 2026-11-29). Three small, reviewable changes:

1. New infrastructure table `app.user_sessions` for in-house authentication.
2. Named CHECK constraints for values the design doc left unresolved and
   which are now approved:
   - users.status: ACTIVE, SUSPENDED, PENDING_DELETION
   - wardrobe_items.availability_status: AVAILABLE, IN_LAUNDRY, STORED_AWAY, RETIRED
   - wardrobe_items.source: MANUAL, PHOTO_CAPTURE, SEED
3. A minimal Western garment taxonomy, `taxonomy_version = 'v1'`, with
   deterministic UUIDs (uuid5) so every environment gets identical ids.

Note for existing databases: step 2 fails if any existing row already holds
a value outside the approved sets. Check first with:
  SELECT DISTINCT status FROM app.users;
  SELECT DISTINCT availability_status, source FROM app.wardrobe_items;

Revision ID: 4c2e9a7b1d05
Revises: 970fe7ad21a4
Create Date: 2026-11-29 13:10:00
"""

import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "4c2e9a7b1d05"
down_revision: str | Sequence[str] | None = "970fe7ad21a4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TAXONOMY_VERSION = "v1"
# Fixed namespace so category ids are identical in every environment.
TAXONOMY_NAMESPACE = uuid.UUID("6f1d9a52-3c1e-4b6a-9f0e-2a7c5d8b4e10")

# Parent -> leaf categories. Western clothing only for v1; the hierarchy is
# open-ended so other regions (e.g. South Asian wear) can be added as a
# later taxonomy version without a schema change.
TAXONOMY_V1: dict[str, list[str]] = {
    "Tops": ["T-shirts", "Shirts", "Polo shirts", "Knitwear", "Sweatshirts and hoodies"],
    "Bottoms": ["Trousers", "Jeans", "Shorts", "Skirts"],
    "Tailoring": ["Suit jackets and blazers", "Waistcoats", "Suit trousers"],
    "Dresses and jumpsuits": ["Dresses", "Jumpsuits"],
    "Outerwear": ["Coats", "Jackets"],
    "Footwear": ["Formal shoes", "Trainers", "Boots", "Sandals"],
    "Accessories": [
        "Ties",
        "Belts",
        "Bags",
        "Hats",
        "Scarves",
        "Jewellery",
        "Watches",
        "Sunglasses",
    ],
}


def category_id(*path: str) -> uuid.UUID:
    return uuid.uuid5(TAXONOMY_NAMESPACE, f"{TAXONOMY_VERSION}/" + "/".join(path))


def _taxonomy_rows() -> list[dict]:
    rows: list[dict] = []
    for parent, leaves in TAXONOMY_V1.items():
        parent_id = category_id(parent)
        rows.append({"id": parent_id, "parent_id": None, "name": parent})
        rows.extend(
            {"id": category_id(parent, leaf), "parent_id": parent_id, "name": leaf}
            for leaf in leaves
        )
    return rows


def upgrade() -> None:
    # 1. Sessions ------------------------------------------------------
    op.create_table(
        "user_sessions",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("csrf_token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("user_agent", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["app.users.id"],
            name=op.f("fk_user_sessions_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_sessions")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_user_sessions_token_hash")),
        schema="app",
    )
    op.create_index(op.f("ix_user_sessions_user_id"), "user_sessions", ["user_id"], schema="app")
    op.create_index(
        op.f("ix_user_sessions_expires_at"), "user_sessions", ["expires_at"], schema="app"
    )

    # 2. Controlled values --------------------------------------------
    op.create_check_constraint(
        op.f("ck_users_status_valid"),
        "users",
        "status IN ('ACTIVE', 'SUSPENDED', 'PENDING_DELETION')",
        schema="app",
    )
    op.create_check_constraint(
        op.f("ck_wardrobe_items_availability_status_valid"),
        "wardrobe_items",
        "availability_status IN ('AVAILABLE', 'IN_LAUNDRY', 'STORED_AWAY', 'RETIRED')",
        schema="app",
    )
    op.create_check_constraint(
        op.f("ck_wardrobe_items_source_valid"),
        "wardrobe_items",
        "source IN ('MANUAL', 'PHOTO_CAPTURE', 'SEED')",
        schema="app",
    )

    # 3. Taxonomy v1 (parents first: rows are inserted in order) -------
    categories = sa.table(
        "categories",
        sa.column("id", sa.UUID()),
        sa.column("parent_id", sa.UUID()),
        sa.column("name", sa.String()),
        sa.column("taxonomy_version", sa.String()),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
        schema="app",
    )
    now = sa.func.now()
    for row in _taxonomy_rows():
        op.execute(
            categories.insert().values(
                **row, taxonomy_version=TAXONOMY_VERSION, created_at=now, updated_at=now
            )
        )


def downgrade() -> None:
    # Leaves first, then parents. Fails (RESTRICT) if any wardrobe item still
    # uses a v1 category -- deliberate: never silently orphan user garments.
    rows = _taxonomy_rows()
    leaf_ids = [str(r["id"]) for r in rows if r["parent_id"] is not None]
    parent_ids = [str(r["id"]) for r in rows if r["parent_id"] is None]
    for ids in (leaf_ids, parent_ids):
        op.execute(
            sa.text("DELETE FROM app.categories WHERE id = ANY(CAST(:ids AS uuid[]))").bindparams(
                ids=ids
            )
        )

    op.drop_constraint(
        op.f("ck_wardrobe_items_source_valid"), "wardrobe_items", schema="app", type_="check"
    )
    op.drop_constraint(
        op.f("ck_wardrobe_items_availability_status_valid"),
        "wardrobe_items",
        schema="app",
        type_="check",
    )
    op.drop_constraint(op.f("ck_users_status_valid"), "users", schema="app", type_="check")

    op.drop_index(op.f("ix_user_sessions_expires_at"), table_name="user_sessions", schema="app")
    op.drop_index(op.f("ix_user_sessions_user_id"), table_name="user_sessions", schema="app")
    op.drop_table("user_sessions", schema="app")
