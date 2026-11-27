"""`shopping_lists`, `shopping_list_items`, `outfit_shopping_suggestions`.

See `docs/architecture/database-design.md` §3.16, §3.17, §3.18.
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Any

from sqlalchemy import CheckConstraint, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from mylo_api.db.base import Base
from mylo_api.db.mixins import CreatedAtMixin, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from mylo_api.models.category import Category
    from mylo_api.models.outfit import Outfit
    from mylo_api.models.user import User

SHOPPING_LIST_ITEM_SOURCES = ("MANUAL", "MYLO_SUGGESTED")
SHOPPING_LIST_ITEM_STATUSES = ("WANTED", "PURCHASED", "NOT_INTERESTED")


class ShoppingList(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A user-created shopping list. A user may have multiple lists.

    ON DELETE: `user_id` -> `users.id` CASCADE.
    """

    __tablename__ = "shopping_lists"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)

    user: Mapped[User] = relationship(back_populates="shopping_lists")
    items: Mapped[list[ShoppingListItem]] = relationship(back_populates="shopping_list")


class ShoppingListItem(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A product/garment idea in a shopping list — not itself a confirmed
    wardrobe item.

    `source` and `status` are stated plainly in the design doc (§3.17),
    not hedged, so both get CHECK constraints.

    There is deliberately **no `user_id` column here**: ownership is
    reached entirely through `shopping_list_id` -> `shopping_lists.user_id`
    (a single path, unlike `outfit_items`/`outfit_shopping_suggestions`
    which each have two independent owned parents to reconcile) — see the
    pre-migration review note on why this table gets no ownership trigger.

    `shopping_list_id` is immutable after creation (enforced by a trigger
    in the migration, not expressible as a table constraint): there is no
    approved feature for moving an item between lists, and leaving it
    mutable would let an `outfit_shopping_suggestions` row's ownership
    link go stale by moving the item to a different user's list after the
    suggestion was created.

    ON DELETE: `shopping_list_id` -> `shopping_lists.id` CASCADE;
    `category_id` -> `categories.id` SET NULL (category is optional here,
    and shopping-list items aren't subject to the leaf-category or
    restrict-deletion rules that apply specifically to `wardrobe_items`).
    """

    __tablename__ = "shopping_list_items"
    __table_args__ = (
        CheckConstraint(f"source IN {SHOPPING_LIST_ITEM_SOURCES}", name="source_valid"),
        CheckConstraint(f"status IN {SHOPPING_LIST_ITEM_STATUSES}", name="status_valid"),
    )

    shopping_list_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("shopping_lists.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    category_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("categories.id", ondelete="SET NULL"), nullable=True, index=True
    )
    attributes: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    source: Mapped[str] = mapped_column(String(30), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False)

    shopping_list: Mapped[ShoppingList] = relationship(back_populates="items")
    category: Mapped[Category | None] = relationship(back_populates="shopping_list_items")
    outfit_suggestions: Mapped[list[OutfitShoppingSuggestion]] = relationship(
        back_populates="shopping_list_item"
    )


class OutfitShoppingSuggestion(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Links an outfit to a shopping-list item suggested to complete it.

    There is deliberately **no `user_id` column here** (per your decision):
    cross-user ownership (the outfit's owner must equal the shopping
    list's owner, reached via `shopping_list_item.shopping_list.user_id` —
    two hops away) is enforced by a Postgres trigger added in the
    migration, not a composite FK.

    Whether duplicate suggestions for the same `(outfit_id,
    shopping_list_item_id)` should be disallowed is explicitly unresolved
    (§3.18) — no uniqueness constraint is added here pending that decision.

    ON DELETE: `outfit_id` -> `outfits.id` CASCADE;
    `shopping_list_item_id` -> `shopping_list_items.id` CASCADE.
    """

    __tablename__ = "outfit_shopping_suggestions"

    outfit_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("outfits.id", ondelete="CASCADE"), nullable=False, index=True
    )
    shopping_list_item_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("shopping_list_items.id", ondelete="CASCADE"), nullable=False, index=True
    )
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    outfit: Mapped[Outfit] = relationship(back_populates="shopping_suggestions")
    shopping_list_item: Mapped[ShoppingListItem] = relationship(back_populates="outfit_suggestions")
