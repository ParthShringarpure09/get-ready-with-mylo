"""`categories` — self-referencing garment category taxonomy.

See `docs/architecture/database-design.md` §3.4.
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, Index, String, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from mylo_api.db.base import Base
from mylo_api.db.mixins import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from mylo_api.models.shopping import ShoppingListItem
    from mylo_api.models.wardrobe import WardrobeItem


class Category(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A node in the global, application-managed category taxonomy.

    Uniqueness of `name` within the same `(parent_id, taxonomy_version)` is
    enforced by two partial unique indexes below, because a plain
    `UNIQUE(parent_id, name, taxonomy_version)` would not catch duplicate
    *root* category names: SQL treats every `NULL` in `parent_id` as
    distinct, so two root rows with the same name wouldn't collide under a
    single constraint.

    Direct/indirect hierarchy-cycle prevention and leaf-only assignment are
    enforced by Postgres triggers (not expressible as table constraints),
    added in the migration — see `docs/architecture/database-design.md`
    implementation notes.

    ON DELETE: `parent_id` self-reference is RESTRICT (a category with
    children cannot be deleted) — this is additional to, and consistent
    with, the explicitly required RESTRICT on `wardrobe_items.category_id`.
    """

    __tablename__ = "categories"
    __table_args__ = (
        Index(
            "uq_categories_parent_name_version",
            "parent_id",
            "name",
            "taxonomy_version",
            unique=True,
            postgresql_where=text("parent_id IS NOT NULL"),
        ),
        Index(
            "uq_categories_root_name_version",
            "name",
            "taxonomy_version",
            unique=True,
            postgresql_where=text("parent_id IS NULL"),
        ),
    )

    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("categories.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    taxonomy_version: Mapped[str] = mapped_column(String(20), nullable=False)

    parent: Mapped[Category | None] = relationship(
        remote_side="Category.id", back_populates="children"
    )
    children: Mapped[list[Category]] = relationship(back_populates="parent")
    wardrobe_items: Mapped[list[WardrobeItem]] = relationship(back_populates="category")
    shopping_list_items: Mapped[list[ShoppingListItem]] = relationship(back_populates="category")
