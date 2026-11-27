"""baseline

Empty baseline revision: establishes the Alembic version table in the `app`
schema. The `app` schema, roles, and pgvector extension are bootstrapped by
`infra/postgres/init/01-create-roles.sh` on first container initialisation,
not by this migration. No product tables exist yet.

Revision ID: 36197e75b240
Revises:
Create Date: 2026-11-27 16:48:01.748226

"""

from collections.abc import Sequence

# revision identifiers, used by Alembic.
revision: str = "36197e75b240"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
