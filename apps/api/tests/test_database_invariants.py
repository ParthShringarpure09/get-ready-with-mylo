"""Database-level invariant tests: category hierarchy, cross-user
ownership triggers, ownership-immutability, and shopping-list-item
immutability.

All tests run against the isolated `mylo_test_db` (via the `test_db_engine`
fixture in `conftest.py`), never `mylo_db`. They require the
`970fe7ad21a4_product_entities` migration to already be applied to
`mylo_test_db` (tables + triggers) — see `test_migrations.py` for that.

Most tests use a single ORM `Session` and `flush()` (not `commit()`) so
that triggers fire within the current transaction, then roll back at
teardown, leaving no residue. The true-concurrency tests need two
independent, genuinely overlapping transactions, so they use two separate
`Session` objects (each its own connection) and commit for real — those
clean up explicitly at the end.
"""

from __future__ import annotations

import threading
import uuid
from collections.abc import Iterator

import pytest
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker

import mylo_api.models  # noqa: F401 - registers table metadata
from mylo_api.models.category import Category
from mylo_api.models.outfit import Outfit, OutfitItem
from mylo_api.models.shopping import OutfitShoppingSuggestion, ShoppingList, ShoppingListItem
from mylo_api.models.user import User
from mylo_api.models.wardrobe import WardrobeItem


@pytest.fixture
def db_session(test_db_engine: Engine) -> Iterator[Session]:
    session = Session(bind=test_db_engine)
    try:
        yield session
    finally:
        session.rollback()
        session.close()


def _unique_email() -> str:
    return f"{uuid.uuid4()}@example.test"


def _make_user(session: Session) -> User:
    user = User(email=_unique_email(), status="ACTIVE")
    session.add(user)
    session.flush()
    return user


def _make_category(session: Session, parent: Category | None = None) -> Category:
    category = Category(
        parent_id=parent.id if parent else None,
        name=f"cat-{uuid.uuid4()}",
        taxonomy_version="v1",
    )
    session.add(category)
    session.flush()
    return category


def _make_wardrobe_item(session: Session, user: User, category: Category) -> WardrobeItem:
    item = WardrobeItem(
        user_id=user.id,
        category_id=category.id,
        title="a garment",
        availability_status="AVAILABLE",
        source="MANUAL",
    )
    session.add(item)
    session.flush()
    return item


def _make_outfit(session: Session, user: User) -> Outfit:
    outfit = Outfit(user_id=user.id, status="GENERATED")
    session.add(outfit)
    session.flush()
    return outfit


def _make_shopping_list(session: Session, user: User) -> ShoppingList:
    shopping_list = ShoppingList(user_id=user.id, name="my list")
    session.add(shopping_list)
    session.flush()
    return shopping_list


def _make_shopping_list_item(session: Session, shopping_list: ShoppingList) -> ShoppingListItem:
    item = ShoppingListItem(
        shopping_list_id=shopping_list.id,
        title="a wishlist item",
        attributes={},
        source="MANUAL",
        status="WANTED",
    )
    session.add(item)
    session.flush()
    return item


# --------------------------------------------------------------------------
# Category hierarchy: cycles
# --------------------------------------------------------------------------


def test_category_hierarchy_rejects_self_parent(db_session: Session) -> None:
    category = _make_category(db_session)
    category.parent_id = category.id
    with pytest.raises(DBAPIError, match="cannot be its own parent"):
        db_session.flush()


def test_category_hierarchy_rejects_indirect_cycle(db_session: Session) -> None:
    a = _make_category(db_session)
    b = _make_category(db_session, parent=a)
    _c = _make_category(db_session, parent=b)  # noqa: F841 - deepens the chain under test

    a.parent_id = _c.id
    with pytest.raises(DBAPIError, match="cycle detected"):
        db_session.flush()


def test_category_hierarchy_allows_legitimate_reparenting(db_session: Session) -> None:
    a = _make_category(db_session)
    b = _make_category(db_session)
    b.parent_id = a.id
    db_session.flush()  # must not raise


# --------------------------------------------------------------------------
# Category hierarchy: bidirectional leaf-category enforcement
# --------------------------------------------------------------------------


def test_wardrobe_item_allows_leaf_category(db_session: Session) -> None:
    user = _make_user(db_session)
    leaf = _make_category(db_session)
    _make_wardrobe_item(db_session, user, leaf)  # must not raise


def test_wardrobe_item_rejects_non_leaf_category(db_session: Session) -> None:
    user = _make_user(db_session)
    parent = _make_category(db_session)
    _make_category(db_session, parent=parent)  # gives `parent` a child

    item = WardrobeItem(
        user_id=user.id,
        category_id=parent.id,
        title="a garment",
        availability_status="AVAILABLE",
        source="MANUAL",
    )
    db_session.add(item)
    with pytest.raises(DBAPIError, match="not a leaf category"):
        db_session.flush()


def test_wardrobe_item_reassignment_rejects_non_leaf_category(db_session: Session) -> None:
    user = _make_user(db_session)
    leaf = _make_category(db_session)
    item = _make_wardrobe_item(db_session, user, leaf)

    non_leaf = _make_category(db_session)
    _make_category(db_session, parent=non_leaf)

    item.category_id = non_leaf.id
    with pytest.raises(DBAPIError, match="not a leaf category"):
        db_session.flush()


def test_category_rejects_child_when_parent_has_wardrobe_item(db_session: Session) -> None:
    user = _make_user(db_session)
    leaf = _make_category(db_session)
    _make_wardrobe_item(db_session, user, leaf)

    with pytest.raises(DBAPIError, match="referenced by a wardrobe item"):
        _make_category(db_session, parent=leaf)


# --------------------------------------------------------------------------
# Category hierarchy: concurrency (true overlapping transactions)
# --------------------------------------------------------------------------


def _sleep(session: Session, seconds: float) -> None:
    session.execute(text("SELECT pg_sleep(:s)"), {"s": seconds})


def test_category_leaf_invariant_concurrency_garment_wins_race(test_db_engine: Engine) -> None:
    """Garment-assignment locks the category first; the concurrent
    child-category insert must block, then see the committed garment and
    be rejected. Mirrors the pre-migration scratch-table verification,
    now against the real migrated schema."""
    SessionFactory = sessionmaker(bind=test_db_engine)
    setup = SessionFactory()
    user = _make_user(setup)
    category = _make_category(setup)
    setup.commit()

    results: dict[str, str] = {}
    locked_event = threading.Event()

    def thread_assign_garment() -> None:
        session = SessionFactory()
        try:
            session.execute(
                text("SELECT id FROM app.categories WHERE id = :id FOR UPDATE"),
                {"id": category.id},
            )
            locked_event.set()
            _sleep(session, 1.0)
            session.add(
                WardrobeItem(
                    user_id=user.id,
                    category_id=category.id,
                    title="garment",
                    availability_status="AVAILABLE",
                    source="MANUAL",
                )
            )
            session.commit()
            results["garment"] = "SUCCESS"
        except Exception as exc:  # noqa: BLE001 - want the real DB error text
            session.rollback()
            results["garment"] = f"FAILED: {exc}"
        finally:
            session.close()

    def thread_add_child_category() -> None:
        locked_event.wait()
        session = SessionFactory()
        try:
            session.add(Category(parent_id=category.id, name="child", taxonomy_version="v1"))
            session.commit()
            results["child"] = "SUCCESS"
        except Exception as exc:  # noqa: BLE001
            session.rollback()
            results["child"] = f"FAILED: {exc}"
        finally:
            session.close()

    t1 = threading.Thread(target=thread_assign_garment)
    t2 = threading.Thread(target=thread_add_child_category)
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    cleanup = SessionFactory()
    cleanup.execute(text("DELETE FROM app.users WHERE id = :id"), {"id": user.id})
    cleanup.execute(text("DELETE FROM app.categories WHERE id = :id"), {"id": category.id})
    cleanup.commit()
    cleanup.close()
    # Close the setup session too: reading expired attributes after its
    # commit opened a new transaction that would otherwise stay open and
    # block later migration tests (e.g. downgrade waiting on table locks).
    setup.close()

    assert results["garment"] == "SUCCESS", results
    assert "referenced by a wardrobe item" in results["child"], results


def test_category_parent_swap_cannot_commit_cycle(test_db_engine: Engine) -> None:
    """Two categories concurrently trying to become each other's parent.
    Safety property: never both succeed, and the final state is never a
    cycle. Run across several trials since the exact race outcome
    (deadlock vs. serialized rejection) depends on scheduling.
    """
    SessionFactory = sessionmaker(bind=test_db_engine)
    n_trials = 5
    violations = []

    for _ in range(n_trials):
        setup = SessionFactory()
        a = _make_category(setup)
        b = _make_category(setup)
        a_id, b_id = a.id, b.id  # capture before commit expires/detaches the objects
        setup.commit()
        setup.close()

        results: dict[str, str] = {}
        barrier = threading.Barrier(2)

        def make_runner(
            this_id: uuid.UUID,
            other_id: uuid.UUID,
            key: str,
            barrier: threading.Barrier,
            results: dict[str, str],
        ):
            def run() -> None:
                session = SessionFactory()
                try:
                    barrier.wait()
                    session.execute(
                        text("UPDATE app.categories SET parent_id = :other WHERE id = :this"),
                        {"other": other_id, "this": this_id},
                    )
                    session.commit()
                    results[key] = "SUCCESS"
                except Exception as exc:  # noqa: BLE001
                    session.rollback()
                    results[key] = f"FAILED: {type(exc).__name__}"
                finally:
                    session.close()

            return run

        t1 = threading.Thread(target=make_runner(a_id, b_id, "1", barrier, results))
        t2 = threading.Thread(target=make_runner(b_id, a_id, "2", barrier, results))
        t1.start()
        t2.start()
        t1.join()
        t2.join()

        check = SessionFactory()
        row_a = check.execute(
            text("SELECT parent_id FROM app.categories WHERE id = :id"), {"id": a_id}
        ).scalar_one()
        row_b = check.execute(
            text("SELECT parent_id FROM app.categories WHERE id = :id"), {"id": b_id}
        ).scalar_one()
        check.execute(
            text("DELETE FROM app.categories WHERE id IN (:a, :b)"), {"a": a_id, "b": b_id}
        )
        check.commit()
        check.close()

        both_succeeded = results.get("1") == "SUCCESS" and results.get("2") == "SUCCESS"
        is_cycle = row_a is not None and row_b is not None
        if both_succeeded or is_cycle:
            violations.append({"results": results, "row_a": row_a, "row_b": row_b})

    assert not violations, f"Invariant violated: {violations}"


# --------------------------------------------------------------------------
# Cross-user ownership triggers
# --------------------------------------------------------------------------


def test_outfit_item_ownership_accepts_matching_owner(db_session: Session) -> None:
    user = _make_user(db_session)
    category = _make_category(db_session)
    outfit = _make_outfit(db_session, user)
    item = _make_wardrobe_item(db_session, user, category)

    db_session.add(
        OutfitItem(outfit_id=outfit.id, wardrobe_item_id=item.id, role="TOP", display_order=0)
    )
    db_session.flush()  # must not raise


def test_outfit_item_ownership_rejects_cross_user_garment(db_session: Session) -> None:
    owner = _make_user(db_session)
    other_user = _make_user(db_session)
    category = _make_category(db_session)
    outfit = _make_outfit(db_session, owner)
    other_users_item = _make_wardrobe_item(db_session, other_user, category)

    db_session.add(
        OutfitItem(
            outfit_id=outfit.id, wardrobe_item_id=other_users_item.id, role="TOP", display_order=0
        )
    )
    with pytest.raises(DBAPIError, match="ownership mismatch"):
        db_session.flush()


def test_outfit_shopping_suggestion_accepts_matching_owner(db_session: Session) -> None:
    user = _make_user(db_session)
    outfit = _make_outfit(db_session, user)
    shopping_list = _make_shopping_list(db_session, user)
    list_item = _make_shopping_list_item(db_session, shopping_list)

    db_session.add(
        OutfitShoppingSuggestion(outfit_id=outfit.id, shopping_list_item_id=list_item.id)
    )
    db_session.flush()  # must not raise


def test_outfit_shopping_suggestion_rejects_cross_user_list_item(db_session: Session) -> None:
    owner = _make_user(db_session)
    other_user = _make_user(db_session)
    outfit = _make_outfit(db_session, owner)
    other_users_list = _make_shopping_list(db_session, other_user)
    other_users_item = _make_shopping_list_item(db_session, other_users_list)

    db_session.add(
        OutfitShoppingSuggestion(outfit_id=outfit.id, shopping_list_item_id=other_users_item.id)
    )
    with pytest.raises(DBAPIError, match="ownership mismatch"):
        db_session.flush()


# --------------------------------------------------------------------------
# user_id immutability (outfits, wardrobe_items, shopping_lists)
# --------------------------------------------------------------------------


def test_outfits_user_id_is_immutable(db_session: Session) -> None:
    user = _make_user(db_session)
    other_user = _make_user(db_session)
    outfit = _make_outfit(db_session, user)

    outfit.user_id = other_user.id
    with pytest.raises(DBAPIError, match="user_id is immutable"):
        db_session.flush()


def test_outfits_other_columns_remain_mutable(db_session: Session) -> None:
    user = _make_user(db_session)
    outfit = _make_outfit(db_session, user)

    outfit.status = "ARCHIVED"
    outfit.explanation = "changed my mind"
    db_session.flush()  # must not raise


def test_wardrobe_items_user_id_is_immutable(db_session: Session) -> None:
    user = _make_user(db_session)
    other_user = _make_user(db_session)
    category = _make_category(db_session)
    item = _make_wardrobe_item(db_session, user, category)

    item.user_id = other_user.id
    with pytest.raises(DBAPIError, match="user_id is immutable"):
        db_session.flush()


def test_shopping_lists_user_id_is_immutable(db_session: Session) -> None:
    user = _make_user(db_session)
    other_user = _make_user(db_session)
    shopping_list = _make_shopping_list(db_session, user)

    shopping_list.user_id = other_user.id
    with pytest.raises(DBAPIError, match="user_id is immutable"):
        db_session.flush()


def test_ownership_immutability_closes_concurrent_reassignment_race(
    test_db_engine: Engine,
) -> None:
    """A concurrent attempt to reassign an outfit's owner must always be
    rejected, even mid-flight relative to a legitimate outfit_item insert
    that depends on the outfit's (unchanging) ownership."""
    SessionFactory = sessionmaker(bind=test_db_engine)
    setup = SessionFactory()
    user = _make_user(setup)
    other_user = _make_user(setup)
    category = _make_category(setup)
    outfit = _make_outfit(setup, user)
    item = _make_wardrobe_item(setup, user, category)
    setup.commit()

    results: dict[str, str] = {}
    locked_event = threading.Event()

    def thread_try_reassign() -> None:
        session = SessionFactory()
        try:
            session.execute(
                text("SELECT id FROM app.outfits WHERE id = :id FOR UPDATE"), {"id": outfit.id}
            )
            locked_event.set()
            _sleep(session, 1.0)
            session.execute(
                text("UPDATE app.outfits SET user_id = :new_user WHERE id = :id"),
                {"new_user": other_user.id, "id": outfit.id},
            )
            session.commit()
            results["reassign"] = "SUCCESS"
        except Exception as exc:  # noqa: BLE001
            session.rollback()
            results["reassign"] = f"FAILED: {exc}"
        finally:
            session.close()

    def thread_insert_outfit_item() -> None:
        locked_event.wait()
        session = SessionFactory()
        try:
            session.add(
                OutfitItem(
                    outfit_id=outfit.id, wardrobe_item_id=item.id, role="TOP", display_order=0
                )
            )
            session.commit()
            results["insert"] = "SUCCESS"
        except Exception as exc:  # noqa: BLE001
            session.rollback()
            results["insert"] = f"FAILED: {exc}"
        finally:
            session.close()

    t1 = threading.Thread(target=thread_try_reassign)
    t2 = threading.Thread(target=thread_insert_outfit_item)
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    cleanup = SessionFactory()
    cleanup.execute(text("DELETE FROM app.outfit_items WHERE outfit_id = :id"), {"id": outfit.id})
    cleanup.execute(text("DELETE FROM app.wardrobe_items WHERE id = :id"), {"id": item.id})
    cleanup.execute(text("DELETE FROM app.outfits WHERE id = :id"), {"id": outfit.id})
    cleanup.execute(text("DELETE FROM app.categories WHERE id = :id"), {"id": category.id})
    cleanup.execute(
        text("DELETE FROM app.users WHERE id IN (:u1, :u2)"), {"u1": user.id, "u2": other_user.id}
    )
    cleanup.commit()
    cleanup.close()
    # Close the setup session too: reading expired attributes after its
    # commit opened a new transaction that would otherwise stay open and
    # block later migration tests (e.g. downgrade waiting on table locks).
    setup.close()

    assert "FAILED" in results["reassign"], results
    assert "immutable" in results["reassign"], results
    assert results["insert"] == "SUCCESS", results


# --------------------------------------------------------------------------
# shopping_list_items.shopping_list_id immutability
# --------------------------------------------------------------------------


def test_shopping_list_item_create_succeeds(db_session: Session) -> None:
    user = _make_user(db_session)
    shopping_list = _make_shopping_list(db_session, user)
    _make_shopping_list_item(db_session, shopping_list)  # must not raise


def test_shopping_list_item_update_title_succeeds(db_session: Session) -> None:
    user = _make_user(db_session)
    shopping_list = _make_shopping_list(db_session, user)
    item = _make_shopping_list_item(db_session, shopping_list)

    item.title = "a different title"
    db_session.flush()  # must not raise


def test_shopping_list_item_update_status_succeeds(db_session: Session) -> None:
    user = _make_user(db_session)
    shopping_list = _make_shopping_list(db_session, user)
    item = _make_shopping_list_item(db_session, shopping_list)

    item.status = "PURCHASED"
    db_session.flush()  # must not raise


def test_shopping_list_item_update_attributes_succeeds(db_session: Session) -> None:
    user = _make_user(db_session)
    shopping_list = _make_shopping_list(db_session, user)
    item = _make_shopping_list_item(db_session, shopping_list)

    item.attributes = {"color": "blue"}
    db_session.flush()  # must not raise


def test_shopping_list_item_shopping_list_id_change_is_rejected(db_session: Session) -> None:
    user = _make_user(db_session)
    list_one = _make_shopping_list(db_session, user)
    list_two = _make_shopping_list(db_session, user)
    item = _make_shopping_list_item(db_session, list_one)

    item.shopping_list_id = list_two.id
    with pytest.raises(DBAPIError, match="shopping_list_id is immutable"):
        db_session.flush()


def test_shopping_list_item_shopping_list_id_unchanged_after_rejected_update(
    db_session: Session,
) -> None:
    user = _make_user(db_session)
    list_one = _make_shopping_list(db_session, user)
    list_two = _make_shopping_list(db_session, user)
    item = _make_shopping_list_item(db_session, list_one)
    user_id, item_id, original_list_id = user.id, item.id, item.shopping_list_id
    # Commit the setup first: rollback() reverts the *whole* transaction,
    # not just the one statement that fails below. Without this commit,
    # rolling back would also undo the item's creation, making the
    # "unchanged" assertion meaningless (there'd be nothing to find).
    db_session.commit()

    item.shopping_list_id = list_two.id
    with pytest.raises(DBAPIError):
        db_session.flush()
    # A failed flush can expunge the offending object from the session's
    # identity map, so `item` itself may no longer be usable afterward —
    # look it up fresh by its captured id rather than refreshing `item`.
    db_session.rollback()

    reloaded = db_session.get(ShoppingListItem, item_id)
    assert reloaded is not None
    assert reloaded.shopping_list_id == original_list_id

    # This test committed its setup (see above), so the fixture's
    # rollback-on-teardown won't remove it; clean up explicitly.
    db_session.execute(text("DELETE FROM app.users WHERE id = :id"), {"id": user_id})
    db_session.commit()
