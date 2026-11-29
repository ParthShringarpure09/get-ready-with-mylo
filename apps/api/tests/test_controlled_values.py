"""Named CHECK constraints added in Phase 2 reject values outside the approved sets."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError


def _insert_user(conn, status: str) -> uuid.UUID:
    user_id = uuid.uuid4()
    conn.execute(
        text(
            "INSERT INTO app.users (id, email, status, created_at) "
            "VALUES (:id, :email, :status, now())"
        ),
        {"id": user_id, "email": f"{user_id}@example.test", "status": status},
    )
    return user_id


def test_user_status_check(test_db_engine: Engine) -> None:
    with test_db_engine.connect() as conn:
        for ok in ("ACTIVE", "SUSPENDED", "PENDING_DELETION"):
            _insert_user(conn, ok)
        with pytest.raises(IntegrityError, match="ck_users_status_valid"):
            _insert_user(conn, "BANNED")
        conn.rollback()


@pytest.mark.parametrize(
    ("column", "value", "constraint"),
    [
        ("availability_status", "LOST", "ck_wardrobe_items_availability_status_valid"),
        ("source", "SCRAPED", "ck_wardrobe_items_source_valid"),
    ],
)
def test_wardrobe_item_checks(test_db_engine: Engine, column, value, constraint) -> None:
    with test_db_engine.connect() as conn:
        user_id = _insert_user(conn, "ACTIVE")
        leaf = conn.execute(
            text("SELECT id FROM app.categories WHERE name = 'Ties' AND taxonomy_version = 'v1'")
        ).scalar_one()
        values = {"availability_status": "AVAILABLE", "source": "MANUAL", column: value}
        with pytest.raises(IntegrityError, match=constraint):
            conn.execute(
                text(
                    "INSERT INTO app.wardrobe_items (id, user_id, category_id, title, attributes,"
                    " availability_status, source, created_at, updated_at) VALUES (:id, :u, :c,"
                    " 't', '{}', :availability_status, :source, now(), now())"
                ),
                {"id": uuid.uuid4(), "u": user_id, "c": leaf, **values},
            )
        conn.rollback()
