"""Authentication: register, login, logout, me, sessions, CSRF, throttling."""

from __future__ import annotations

from sqlalchemy import text

from api_helpers import API, PASSWORD, new_client, unique_email


def test_register_login_me_logout_round_trip(api) -> None:
    me = api.sign_up_and_in()

    r = me.client.get(f"{API}/auth/me")
    assert r.status_code == 200
    body = r.json()
    assert body["user"]["email"] == me.email
    assert body["user"]["status"] == "ACTIVE"
    assert body["profile"]["locale"] == "en-GB"
    assert "password_hash" not in body["user"]

    assert me.client.post(f"{API}/auth/logout").status_code == 204
    assert me.client.get(f"{API}/auth/me").status_code == 401


def test_session_cookie_flags(api) -> None:
    email = unique_email()
    client = new_client()
    client.post(f"{API}/auth/register", json={"email": email, "password": PASSWORD})
    r = client.post(f"{API}/auth/login", json={"email": email, "password": PASSWORD})
    cookies = r.headers.get_list("set-cookie")
    session = next(c for c in cookies if c.startswith("mylo_session="))
    csrf = next(c for c in cookies if c.startswith("mylo_csrf="))
    assert "HttpOnly" in session and "Secure" in session and "SameSite=lax" in session
    assert "HttpOnly" not in csrf and "Secure" in csrf


def test_password_is_stored_as_argon2id_and_token_only_as_hash(api, test_db_engine) -> None:
    me = api.sign_up_and_in()
    raw_cookie = me.client.cookies.get("mylo_session")
    with test_db_engine.connect() as conn:
        pw_hash = conn.execute(
            text("SELECT password_hash FROM app.users WHERE id = :id"), {"id": me.user_id}
        ).scalar_one()
        stored = conn.execute(
            text("SELECT token_hash FROM app.user_sessions WHERE user_id = :id"),
            {"id": me.user_id},
        ).scalar_one()
    assert pw_hash.startswith("$argon2id$")
    assert PASSWORD not in pw_hash
    assert raw_cookie and stored != raw_cookie and len(stored) == 64


def test_duplicate_email_is_rejected_case_insensitively(api) -> None:
    me = api.sign_up_and_in()
    r = new_client().post(
        f"{API}/auth/register", json={"email": me.email.upper(), "password": PASSWORD}
    )
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "email_taken"


def test_short_password_rejected_without_echoing_it(api) -> None:
    r = new_client().post(
        f"{API}/auth/register", json={"email": unique_email(), "password": "short-pass"}
    )
    assert r.status_code == 422
    assert "short-pass" not in r.text


def test_wrong_password_and_unknown_email_look_identical(api) -> None:
    me = api.sign_up_and_in()
    client = new_client()
    wrong = client.post(f"{API}/auth/login", json={"email": me.email, "password": "nope" * 4})
    unknown = client.post(
        f"{API}/auth/login", json={"email": unique_email(), "password": "nope" * 4}
    )
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_inactive_account_cannot_log_in_and_loses_sessions(api, test_db_engine) -> None:
    me = api.sign_up_and_in()
    with test_db_engine.begin() as conn:
        conn.execute(
            text("UPDATE app.users SET status = 'SUSPENDED' WHERE id = :id"), {"id": me.user_id}
        )
    assert me.client.get(f"{API}/auth/me").status_code == 401
    r = new_client().post(f"{API}/auth/login", json={"email": me.email, "password": PASSWORD})
    assert r.status_code == 403


def test_expired_and_revoked_sessions_are_rejected(api, test_db_engine) -> None:
    expired, revoked = api.sign_up_and_in(), api.sign_up_and_in()
    with test_db_engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE app.user_sessions SET expires_at = now() - interval '1 second' "
                "WHERE user_id = :id"
            ),
            {"id": expired.user_id},
        )
        conn.execute(
            text("UPDATE app.user_sessions SET revoked_at = now() WHERE user_id = :id"),
            {"id": revoked.user_id},
        )
    assert expired.client.get(f"{API}/auth/me").status_code == 401
    assert revoked.client.get(f"{API}/auth/me").status_code == 401


def test_forged_cookie_is_rejected(api) -> None:
    client = new_client()
    client.cookies.set("mylo_session", "not-a-real-token", domain="testserver")
    assert client.get(f"{API}/auth/me").status_code == 401


def test_state_changing_request_needs_csrf_header(api) -> None:
    me = api.sign_up_and_in()
    del me.client.headers["X-CSRF-Token"]
    r = me.client.post(f"{API}/auth/logout")
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "csrf_failed"

    me.client.headers["X-CSRF-Token"] = "wrong"
    assert me.client.post(f"{API}/auth/logout").status_code == 403

    me.client.headers["X-CSRF-Token"] = me.csrf
    assert me.client.post(f"{API}/auth/logout").status_code == 204


def test_login_is_throttled_per_email(api) -> None:
    me = api.sign_up_and_in()
    client = new_client()
    codes = [
        client.post(f"{API}/auth/login", json={"email": me.email, "password": "x" * 12}).status_code
        for _ in range(11)
    ]
    # sign_up_and_in already used 1 attempt for this email; limit is 10.
    assert codes[:9] == [401] * 9
    assert codes[-1] == 429


def test_profile_get_and_patch(api) -> None:
    me = api.sign_up_and_in()
    r = me.client.patch(
        f"{API}/me/profile",
        json={"locale": "en-IN", "style_preferences": {"likes": ["navy", "tailoring"]}},
    )
    assert r.status_code == 200
    assert r.json()["locale"] == "en-IN"
    assert me.client.get(f"{API}/me/profile").json()["style_preferences"] == {
        "likes": ["navy", "tailoring"]
    }
    assert me.client.patch(f"{API}/me/profile", json={"locale": None}).status_code == 422
