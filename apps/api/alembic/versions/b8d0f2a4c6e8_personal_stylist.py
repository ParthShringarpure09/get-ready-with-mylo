"""Personal Stylist: chat sessions, briefs, saved outfits, finalised values

Change control approved 30 Nov 2026 (docs/architecture/stylist.md):

- New tables: styling_sessions, styling_messages, styling_briefs (the
  inspectable plan), styling_events (a turn's progress stream).
- outfits: name, details (slot snapshot and what was shown), saved_at,
  last_worn_at.
- Finalised controlled values (left open in the database design until now):
  outfit status, outfit item role, feedback event type, preference
  provenance (and confidence 0..1).
- Taxonomy v1 gains two leaves: "Tops and blouses" (Tops) and "Heels"
  (Footwear), with the same deterministic id scheme.
- processing_jobs.kind and ai_usage_events.operation gain STYLING_TURN.

Revision ID: b8d0f2a4c6e8
Revises: a3c5e7f9b1d6
Create Date: 2026-11-30 19:00:00
"""

import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "b8d0f2a4c6e8"
down_revision: str | Sequence[str] | None = "a3c5e7f9b1d6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Same scheme as 4c2e9a7b1d05 so ids match in every environment.
TAXONOMY_NAMESPACE = uuid.UUID("6f1d9a52-3c1e-4b6a-9f0e-2a7c5d8b4e10")
NEW_LEAVES = [("Tops", "Tops and blouses"), ("Footwear", "Heels")]


def category_id(*path: str) -> uuid.UUID:
    return uuid.uuid5(TAXONOMY_NAMESPACE, "v1/" + "/".join(path))


OUTFIT_STATUSES = "('GENERATED', 'SAVED', 'DISMISSED', 'ARCHIVED')"
OUTFIT_ROLES = "('top', 'bottom', 'one_piece', 'outer', 'shoes', 'bag', 'accessory')"
FEEDBACK = (
    "('LIKED', 'DISLIKED', 'SAVED', 'UNSAVED', 'WORN', 'SKIPPED', 'SELECTED', 'SWAPPED', "
    "'ANOTHER_LOOK')"
)
PROVENANCE = "('USER_STATED', 'INFERRED')"
KIND_OLD = "('GARMENT_PHOTO_ANALYSIS', 'GARMENT_RECONSTRUCTION', 'GARMENT_EMBEDDING')"
KIND_NEW = (
    "('GARMENT_PHOTO_ANALYSIS', 'GARMENT_RECONSTRUCTION', 'GARMENT_EMBEDDING', 'STYLING_TURN')"
)
OP_OLD = (
    "('GARMENT_PHOTO_ANALYSIS', 'GARMENT_RECONSTRUCTION', 'GARMENT_EMBEDDING', 'ASSISTANT_CHAT', "
    "'RECEIPT_READING', 'GUIDE_CHAT')"
)
OP_NEW = (
    "('GARMENT_PHOTO_ANALYSIS', 'GARMENT_RECONSTRUCTION', 'GARMENT_EMBEDDING', 'ASSISTANT_CHAT', "
    "'RECEIPT_READING', 'GUIDE_CHAT', 'STYLING_TURN')"
)


def _swap_check(table: str, name: str, condition: str) -> None:
    op.drop_constraint(op.f(name), table, schema="app", type_="check")
    op.create_check_constraint(op.f(name), table, condition, schema="app")


def upgrade() -> None:
    op.create_table(
        "styling_sessions",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("title", sa.String(length=120), nullable=True),
        sa.Column("state", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["app.users.id"],
            name=op.f("fk_styling_sessions_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_styling_sessions")),
        sa.UniqueConstraint("id", "user_id", name="uq_styling_sessions_id_user_id"),
        schema="app",
    )
    op.create_index(
        op.f("ix_styling_sessions_user_id"),
        "styling_sessions",
        ["user_id"],
        unique=False,
        schema="app",
    )
    op.create_table(
        "styling_briefs",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("session_id", sa.UUID(), nullable=False),
        sa.Column("context_id", sa.UUID(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("brief", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("provenance", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('PROPOSED', 'ACCEPTED', 'SUPERSEDED')",
            name=op.f("ck_styling_briefs_status_valid"),
        ),
        sa.CheckConstraint("version >= 1", name=op.f("ck_styling_briefs_version_positive")),
        sa.ForeignKeyConstraint(
            ["context_id", "user_id"],
            ["app.contexts.id", "app.contexts.user_id"],
            name="context_user",
            ondelete="SET NULL (context_id)",
        ),
        sa.ForeignKeyConstraint(
            ["session_id", "user_id"],
            ["app.styling_sessions.id", "app.styling_sessions.user_id"],
            name="session_user",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["app.users.id"],
            name=op.f("fk_styling_briefs_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_styling_briefs")),
        sa.UniqueConstraint("id", "user_id", name="uq_styling_briefs_id_user_id"),
        schema="app",
    )
    op.create_index(
        op.f("ix_styling_briefs_session_id"),
        "styling_briefs",
        ["session_id"],
        unique=False,
        schema="app",
    )
    op.create_index(
        op.f("ix_styling_briefs_user_id"), "styling_briefs", ["user_id"], unique=False, schema="app"
    )
    op.create_table(
        "styling_messages",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("session_id", sa.UUID(), nullable=False),
        sa.Column("role", sa.String(length=10), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("role IN ('user', 'mylo')", name=op.f("ck_styling_messages_role_valid")),
        sa.ForeignKeyConstraint(
            ["session_id", "user_id"],
            ["app.styling_sessions.id", "app.styling_sessions.user_id"],
            name="session_user",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["app.users.id"],
            name=op.f("fk_styling_messages_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_styling_messages")),
        schema="app",
    )
    op.create_index(
        "ix_styling_messages_session_created",
        "styling_messages",
        ["session_id", "created_at"],
        unique=False,
        schema="app",
    )
    op.create_index(
        op.f("ix_styling_messages_user_id"),
        "styling_messages",
        ["user_id"],
        unique=False,
        schema="app",
    )
    op.create_table(
        "styling_events",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("job_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("type", sa.String(length=30), nullable=False),
        sa.Column("data", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["app.processing_jobs.id"],
            name=op.f("fk_styling_events_job_id_processing_jobs"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["app.users.id"],
            name=op.f("fk_styling_events_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_styling_events")),
        schema="app",
    )
    op.create_index(
        "ix_styling_events_job_id_id",
        "styling_events",
        ["job_id", "id"],
        unique=False,
        schema="app",
    )
    op.create_index(
        op.f("ix_styling_events_user_id"), "styling_events", ["user_id"], unique=False, schema="app"
    )
    op.add_column("outfits", sa.Column("name", sa.String(length=80), nullable=True), schema="app")
    op.add_column(
        "outfits",
        sa.Column(
            "details",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        schema="app",
    )
    op.alter_column("outfits", "details", server_default=None, schema="app")
    op.add_column(
        "outfits", sa.Column("saved_at", sa.DateTime(timezone=True), nullable=True), schema="app"
    )
    op.add_column(
        "outfits",
        sa.Column("last_worn_at", sa.DateTime(timezone=True), nullable=True),
        schema="app",
    )

    # Finalised controlled values.
    op.create_check_constraint(
        op.f("ck_outfits_status_valid"), "outfits", f"status IN {OUTFIT_STATUSES}", schema="app"
    )
    op.create_check_constraint(
        op.f("ck_outfit_items_role_valid"), "outfit_items", f"role IN {OUTFIT_ROLES}", schema="app"
    )
    op.create_check_constraint(
        op.f("ck_feedback_events_event_type_valid"),
        "feedback_events",
        f"event_type IN {FEEDBACK}",
        schema="app",
    )
    op.create_check_constraint(
        op.f("ck_preference_profiles_provenance_valid"),
        "preference_profiles",
        f"provenance IN {PROVENANCE}",
        schema="app",
    )
    op.create_check_constraint(
        op.f("ck_preference_profiles_confidence_range"),
        "preference_profiles",
        "confidence IS NULL OR (confidence >= 0 AND confidence <= 1)",
        schema="app",
    )
    _swap_check("processing_jobs", "ck_processing_jobs_kind_valid", f"kind IN {KIND_NEW}")
    _swap_check("ai_usage_events", "ck_ai_usage_events_operation_valid", f"operation IN {OP_NEW}")

    # Two more leaf categories in taxonomy v1.
    for parent, leaf in NEW_LEAVES:
        op.execute(
            sa.text(
                "INSERT INTO app.categories (id, parent_id, name, taxonomy_version, created_at,"
                " updated_at) VALUES (:id, :parent, :name, 'v1', now(), now())"
            ).bindparams(id=category_id(parent, leaf), parent=category_id(parent), name=leaf)
        )


def downgrade() -> None:
    # Fails if a garment still uses a new category: never orphan garments.
    for parent, leaf in NEW_LEAVES:
        op.execute(
            sa.text("DELETE FROM app.categories WHERE id = :id").bindparams(
                id=category_id(parent, leaf)
            )
        )
    op.execute("DELETE FROM app.ai_usage_events WHERE operation = 'STYLING_TURN'")
    op.execute("DELETE FROM app.processing_jobs WHERE kind = 'STYLING_TURN'")
    _swap_check("ai_usage_events", "ck_ai_usage_events_operation_valid", f"operation IN {OP_OLD}")
    _swap_check("processing_jobs", "ck_processing_jobs_kind_valid", f"kind IN {KIND_OLD}")
    for table, name in (
        ("preference_profiles", "ck_preference_profiles_confidence_range"),
        ("preference_profiles", "ck_preference_profiles_provenance_valid"),
        ("feedback_events", "ck_feedback_events_event_type_valid"),
        ("outfit_items", "ck_outfit_items_role_valid"),
        ("outfits", "ck_outfits_status_valid"),
    ):
        op.drop_constraint(op.f(name), table, schema="app", type_="check")
    op.drop_column("outfits", "last_worn_at", schema="app")
    op.drop_column("outfits", "saved_at", schema="app")
    op.drop_column("outfits", "details", schema="app")
    op.drop_column("outfits", "name", schema="app")
    op.drop_index(op.f("ix_styling_events_user_id"), table_name="styling_events", schema="app")
    op.drop_index("ix_styling_events_job_id_id", table_name="styling_events", schema="app")
    op.drop_table("styling_events", schema="app")
    op.drop_index(op.f("ix_styling_messages_user_id"), table_name="styling_messages", schema="app")
    op.drop_index(
        "ix_styling_messages_session_created", table_name="styling_messages", schema="app"
    )
    op.drop_table("styling_messages", schema="app")
    op.drop_index(op.f("ix_styling_briefs_user_id"), table_name="styling_briefs", schema="app")
    op.drop_index(op.f("ix_styling_briefs_session_id"), table_name="styling_briefs", schema="app")
    op.drop_table("styling_briefs", schema="app")
    op.drop_index(op.f("ix_styling_sessions_user_id"), table_name="styling_sessions", schema="app")
    op.drop_table("styling_sessions", schema="app")
