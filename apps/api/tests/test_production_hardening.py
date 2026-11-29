"""Production hardening: account deletion, data export, spending cap,
request ids, error shape, security headers, docs switch, JSON logs."""

from __future__ import annotations

import io
import json
import logging
import zipfile

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import text

from api_helpers import API, PASSWORD
from capture_helpers import FakeAnalyzer, FakeGenerator, make_photo
from mylo_api.account.service import _SKIP_TABLES, user_tables
from mylo_api.config import Settings, get_settings
from mylo_api.core import ai_budget
from mylo_api.core.logs import JsonFormatter, RequestIdFilter, request_id_var
from mylo_api.db.base import Base
from mylo_api.main import app, create_app
from mylo_api.media.storage import user_prefix

# --- helpers ---------------------------------------------------------------


def consenting(api):
    me = api.sign_up_and_in()
    me.client.patch(f"{API}/me/profile", json={"settings": {"ai_processing_consent": True}})
    return me


def with_garments(api, run_worker, seed=0):
    """A user with an analysed photo, a confirmed garment and its generated image."""
    me = consenting(api)
    r = me.client.post(f"{API}/uploads", files={"file": ("a.jpg", make_photo(seed), "image/jpeg")})
    assert r.status_code in (201, 202), r.text
    run_worker(FakeAnalyzer(), max_jobs=1)
    cap = me.client.get(f"{API}/captures").json()[0]
    item = me.client.post(f"{API}/captures/{cap['id']}/confirm", json={}).json()
    run_worker(generator=FakeGenerator())
    return me, item


def stored_files(storage, user_id) -> list[str]:
    folder = storage.root / user_prefix(user_id).rstrip("/")
    return [str(p.relative_to(folder)) for p in folder.rglob("*") if p.is_file()]


def delete_me(client, password=PASSWORD):
    return client.request("DELETE", f"{API}/me", json={"password": password})


# --- account deletion ------------------------------------------------------


def test_delete_account_removes_rows_files_and_session(
    api, storage, run_worker, test_db_engine
) -> None:
    me, item = with_garments(api, run_worker)
    other, other_item = with_garments(api, run_worker, seed=7)
    assert len(stored_files(storage, me.user_id)) >= 3  # photo, crop, generated

    r = delete_me(me.client)
    assert r.status_code == 204
    assert "mylo_session=" in r.headers.get("set-cookie", "")  # cookies cleared

    with test_db_engine.connect() as conn:
        assert (
            conn.scalar(text("SELECT count(*) FROM app.users WHERE id = :u"), {"u": me.user_id})
            == 0
        )
        for table in ("wardrobe_items", "media_uploads", "processing_jobs", "user_sessions"):
            n = conn.scalar(
                text(f"SELECT count(*) FROM app.{table} WHERE user_id = :u"), {"u": me.user_id}
            )
            assert n == 0, table
        # Spend is kept, without the link to the person.
        anon = conn.scalar(text("SELECT count(*) FROM app.ai_usage_events WHERE user_id IS NULL"))
        assert anon >= 2
    assert stored_files(storage, me.user_id) == []
    assert me.client.get(f"{API}/auth/me").status_code == 401

    # Nobody else is touched.
    assert other.client.get(f"{API}/wardrobe/items/{other_item['id']}").status_code == 200
    assert stored_files(storage, other.user_id)


def test_delete_account_needs_the_right_password_and_csrf(api, storage) -> None:
    me = api.sign_up_and_in()
    r = delete_me(me.client, "not the password")
    assert r.status_code == 403 and r.json()["error"]["code"] == "password_incorrect"
    assert me.client.get(f"{API}/auth/me").status_code == 200

    no_csrf = me.client.headers.pop("X-CSRF-Token")
    assert delete_me(me.client).status_code == 403  # csrf_failed
    me.client.headers["X-CSRF-Token"] = no_csrf
    assert delete_me(me.client).status_code == 204


def test_delete_account_password_attempts_are_throttled(api, storage, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "login_max_attempts_per_email", 3)  # login used one
    me = api.sign_up_and_in()
    codes = [delete_me(me.client, "wrong").status_code for _ in range(3)]
    assert codes == [403, 403, 429]


def test_storage_delete_prefix_rejects_bad_prefixes(storage) -> None:
    for bad in ("users/x", "../etc/", "users/../"):
        with pytest.raises(ValueError):
            storage.delete_prefix(bad)
    assert storage.delete_prefix("users/nobody/") == 0


# --- data export -----------------------------------------------------------


def test_export_contains_my_data_and_files_only(api, storage, run_worker) -> None:
    me, item = with_garments(api, run_worker)
    other, other_item = with_garments(api, run_worker, seed=3)

    r = me.client.get(f"{API}/me/export")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    assert "attachment" in r.headers["content-disposition"]
    zf = zipfile.ZipFile(io.BytesIO(r.content))
    names = set(zf.namelist())
    assert {"README.txt", "account.json", "data/wardrobe_items.json"} <= names
    assert json.loads(zf.read("account.json"))["email"] == me.email

    items = json.loads(zf.read("data/wardrobe_items.json"))
    assert [i["id"] for i in items] == [item["id"]]
    assets = json.loads(zf.read("data/garment_assets.json"))
    assert {a["asset_type"] for a in assets} >= {"ORIGINAL"}
    files = [n for n in names if n.startswith("files/")]
    assert any(n.startswith("files/uploads/") for n in files)
    assert any(n.startswith("files/generated/") for n in files)

    blob = b"".join(zf.read(n) for n in names if n.endswith(".json"))
    assert b"password_hash" not in blob and b"token_hash" not in blob
    assert other.email.encode() not in blob and other_item["id"].encode() not in blob
    assert b'"embedding"' not in blob

    assert me.client.get(f"{API}/me/export").status_code == 429  # once per 10 minutes


def test_export_reaches_every_table_that_holds_user_data() -> None:
    """A new table must be reachable from a user, or added to the skip list
    on purpose. Otherwise exports would silently miss it."""
    exported = {t.name for t, _ in user_tables()}
    every = {t.name for t in Base.metadata.sorted_tables} - _SKIP_TABLES
    assert exported == every


# --- spending cap ----------------------------------------------------------


def test_uploads_are_refused_when_the_budget_is_used_up(api, storage, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "ai_monthly_budget_usd", 0.0)
    me = consenting(api)
    r = me.client.post(f"{API}/uploads", files={"file": ("a.jpg", make_photo(), "image/jpeg")})
    assert r.status_code == 503 and r.json()["error"]["code"] == "ai_paused"


def test_worker_records_spend_and_defers_jobs_past_the_cap(
    api, storage, run_worker, monkeypatch, test_db_engine
) -> None:
    s = get_settings()
    me = consenting(api)
    for seed in (1, 2):
        me.client.post(f"{API}/uploads", files={"file": ("a.jpg", make_photo(seed), "image/jpeg")})
    # Room for exactly one analysis.
    monkeypatch.setattr(s, "ai_monthly_budget_usd", s.ai_cost_photo_analysis_usd * 1.5)

    analyzer = FakeAnalyzer()
    run_worker(analyzer, max_jobs=5)
    assert analyzer.calls == 1

    with test_db_engine.connect() as conn:
        jobs = conn.execute(
            text(
                "SELECT status, attempts, last_error, run_after > now() AS later "
                "FROM app.processing_jobs WHERE user_id = :u AND kind = 'GARMENT_PHOTO_ANALYSIS' "
                "ORDER BY status"
            ),
            {"u": me.user_id},
        ).all()
        spend = conn.execute(
            text(
                "SELECT operation, estimated_cost_usd, user_id FROM app.ai_usage_events "
                "WHERE user_id = :u"
            ),
            {"u": me.user_id},
        ).all()
    completed, waiting = jobs
    assert completed.status == "COMPLETED"
    assert waiting.status == "QUEUED" and waiting.attempts == 0 and waiting.later
    assert "budget" in waiting.last_error
    assert [(op, float(c)) for op, c, _ in spend] == [
        ("GARMENT_PHOTO_ANALYSIS", s.ai_cost_photo_analysis_usd)
    ]


def test_image_regeneration_and_semantic_search_pause_with_the_budget(
    api, storage, run_worker, monkeypatch
) -> None:
    me, item = with_garments(api, run_worker)
    monkeypatch.setattr(get_settings(), "ai_monthly_budget_usd", 0.0)
    r = me.client.post(f"{API}/wardrobe/items/{item['id']}/reconstruct")
    assert r.status_code == 503 and r.json()["error"]["code"] == "ai_paused"
    r = me.client.post(f"{API}/search", json={"query": "navy jacket"})
    assert r.status_code == 200 and r.json()["semantic_used"] is False


def test_budget_month_start_is_utc_first_of_month() -> None:
    from datetime import UTC, datetime, timedelta, timezone

    late = datetime(2026, 12, 1, 0, 30, tzinfo=timezone(timedelta(hours=1)))  # 23:30 UTC Nov 30
    assert ai_budget.month_start(late) == datetime(2026, 11, 1, tzinfo=UTC)


# --- request ids, errors, headers -----------------------------------------


def test_every_response_has_a_request_id_and_security_headers(api) -> None:
    client = TestClient(app, base_url="https://testserver")
    r = client.get("/health")
    rid = r.headers["x-request-id"]
    assert len(rid) == 32
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    assert r.headers["referrer-policy"] == "no-referrer"
    assert r.headers["content-security-policy"].startswith("default-src 'none'")
    assert r.headers["cache-control"] == "no-store"
    assert "strict-transport-security" not in r.headers  # production only

    assert (
        client.get("/health", headers={"X-Request-ID": "lb-abc12345"}).headers["x-request-id"]
        == "lb-abc12345"
    )
    forged = client.get("/health", headers={"X-Request-ID": "bad id\nINJECTED"})
    assert forged.headers["x-request-id"] != "bad id\nINJECTED"

    err = client.get(f"{API}/auth/me")  # 401, still has headers
    assert err.status_code == 401 and "x-request-id" in err.headers


def test_image_responses_keep_their_own_cache_policy(api, storage, run_worker) -> None:
    me, item = with_garments(api, run_worker)
    img = me.client.get(f"{API}/wardrobe/items/{item['id']}/image")
    assert img.headers["cache-control"] == "private, max-age=300"


def test_unhandled_errors_use_the_error_shape_with_the_request_id() -> None:
    crash_app = create_app()

    @crash_app.get("/boom")
    def boom() -> None:
        raise RuntimeError("secret detail that must not leak")

    r = TestClient(crash_app, raise_server_exceptions=False).get("/boom")
    assert r.status_code == 500
    body = r.json()["error"]
    assert body["code"] == "internal_error"
    assert body["request_id"] == r.headers["x-request-id"]
    assert "secret" not in r.text
    assert r.headers["x-content-type-options"] == "nosniff"


def test_readiness_checks_the_database() -> None:
    r = TestClient(app).get("/health/ready")
    assert r.status_code == 200 and r.json() == {"status": "ready"}


# --- docs switch and production guards ------------------------------------


def _settings(**kw) -> Settings:
    return Settings(postgres_app_password="x", **kw)


def test_docs_are_on_in_development_and_off_in_production() -> None:
    assert TestClient(app).get("/openapi.json").status_code == 200
    prod = TestClient(create_app(_settings(environment="production")))
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert prod.get(path).status_code == 404, path
    r = prod.get("/health")
    assert r.headers["strict-transport-security"].startswith("max-age=")


def test_production_refuses_unsafe_settings() -> None:
    with pytest.raises(ValidationError, match="COOKIE_SECURE"):
        _settings(environment="production", cookie_secure=False)
    with pytest.raises(ValidationError, match="EXPOSE_DOCS"):
        _settings(environment="production", expose_docs=True)
    assert _settings(environment="production").json_logs is True
    assert _settings(environment="development").json_logs is False


# --- JSON logs ------------------------------------------------------------


def test_json_log_lines_carry_request_id_and_extra_fields() -> None:
    record = logging.LogRecord(
        "mylo_api.test", logging.INFO, __file__, 1, "job %s", ("done",), None
    )
    record.kind = "GARMENT_PHOTO_ANALYSIS"
    token = request_id_var.set("req-123")
    try:
        RequestIdFilter().filter(record)
    finally:
        request_id_var.reset(token)
    line = json.loads(JsonFormatter().format(record))
    assert line["message"] == "job done" and line["level"] == "INFO"
    assert line["request_id"] == "req-123"
    assert line["kind"] == "GARMENT_PHOTO_ANALYSIS"


# --- client IP behind proxies -------------------------------------------


@pytest.mark.parametrize(
    ("hops", "forwarded", "expected"),
    [
        (0, "6.6.6.6", "10.0.0.9"),  # no trusted proxy: the header is ignored
        (1, "6.6.6.6, 203.0.113.7", "203.0.113.7"),  # LB appended the real IP; spoof ignored
        (1, "203.0.113.7", "203.0.113.7"),
        (2, "203.0.113.7, 10.1.1.1", "203.0.113.7"),
        (2, "203.0.113.7", "10.0.0.9"),  # fewer entries than hops: fall back to the peer
    ],
)
def test_client_ip_uses_only_entries_added_by_trusted_proxies(
    monkeypatch, hops, forwarded, expected
) -> None:
    from starlette.requests import Request

    from mylo_api.auth.routes import _client_ip

    monkeypatch.setattr(get_settings(), "trusted_proxy_hops", hops)
    scope = {
        "type": "http",
        "headers": [(b"x-forwarded-for", forwarded.encode())],
        "client": ("10.0.0.9", 50000),
    }
    assert _client_ip(Request(scope)) == expected
