"""Shared helpers for API tests.

API tests run the real FastAPI app against the isolated `mylo_test_db`
(app role, no DDL), via a `get_db` override. Every user a test creates is
deleted afterwards (sessions, profile and wardrobe items cascade).
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from dataclasses import dataclass

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from mylo_api.account.routes import export_limiter
from mylo_api.core.rate_limit import login_limiter
from mylo_api.db.session import get_db
from mylo_api.main import app

PASSWORD = "correct horse battery staple"
API = "/api/v1"


@dataclass
class SignedIn:
    client: TestClient
    user_id: uuid.UUID
    email: str
    csrf: str


def new_client() -> TestClient:
    # https so the Secure cookies are sent back by the test client.
    return TestClient(app, base_url="https://testserver")


def unique_email() -> str:
    return f"pytest-{uuid.uuid4().hex[:12]}@example.com"


@pytest.fixture
def api(test_db_engine: Engine) -> Iterator[type]:
    """Point the app at mylo_test_db and clean up created users afterwards."""

    def _db() -> Iterator[Session]:
        db = Session(bind=test_db_engine, expire_on_commit=False)
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _db
    login_limiter.reset()
    export_limiter.reset()
    try:
        yield _Api
    finally:
        app.dependency_overrides.pop(get_db, None)
        login_limiter.reset()
        with test_db_engine.begin() as conn:
            conn.execute(text("DELETE FROM app.users WHERE email LIKE 'pytest-%@example.com'"))
            # The spending ledger keeps rows after users go (SET NULL). In the
            # test database they would pile up and eventually trip the cap.
            conn.execute(text("DELETE FROM app.ai_usage_events"))


class _Api:
    @staticmethod
    def sign_up_and_in(email: str | None = None) -> SignedIn:
        email = email or unique_email()
        client = new_client()
        r = client.post(f"{API}/auth/register", json={"email": email, "password": PASSWORD})
        assert r.status_code == 201, r.text
        r = client.post(f"{API}/auth/login", json={"email": email, "password": PASSWORD})
        assert r.status_code == 200, r.text
        body = r.json()
        client.headers["X-CSRF-Token"] = body["csrf_token"]
        return SignedIn(client, uuid.UUID(body["user"]["id"]), email, body["csrf_token"])

    @staticmethod
    def leaf_category_id(client: TestClient, name: str = "Ties") -> str:
        cats = client.get(f"{API}/categories").json()
        return next(c["id"] for c in cats if c["name"] == name and c["is_leaf"])

    @staticmethod
    def parent_category_id(client: TestClient, name: str = "Accessories") -> str:
        cats = client.get(f"{API}/categories").json()
        return next(c["id"] for c in cats if c["name"] == name and not c["is_leaf"])
