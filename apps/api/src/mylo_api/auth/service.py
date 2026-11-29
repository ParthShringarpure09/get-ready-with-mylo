"""Registration, login and session lifecycle."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from mylo_api.config import get_settings
from mylo_api.core import security
from mylo_api.core.errors import ApiError
from mylo_api.models.profile import UserProfile
from mylo_api.models.session import UserSession
from mylo_api.models.user import User

DEFAULT_LOCALE = "en-GB"
# Refresh `last_seen_at` / sliding expiry at most this often per session,
# so ordinary reads don't write to the database on every request.
_TOUCH_INTERVAL = timedelta(minutes=5)


def _now() -> datetime:
    return datetime.now(UTC)


def normalise_email(email: str) -> str:
    return email.strip().lower()


@dataclass(frozen=True)
class IssuedSession:
    """Plaintext tokens exist only here, on their way into cookies."""

    session_token: str
    csrf_token: str
    expires_at: datetime


def register(db: Session, email: str, password: str) -> User:
    email = normalise_email(email)
    if db.scalar(select(User.id).where(func.lower(User.email) == email)) is not None:
        raise ApiError(409, "email_taken", "An account with this email already exists.")

    user = User(email=email, password_hash=security.hash_password(password), status="ACTIVE")
    db.add(user)
    db.flush()
    db.add(UserProfile(user_id=user.id, locale=DEFAULT_LOCALE, settings={}))
    try:
        db.commit()
    except IntegrityError as exc:  # concurrent registration with the same email
        db.rollback()
        raise ApiError(409, "email_taken", "An account with this email already exists.") from exc
    return user


def authenticate(db: Session, email: str, password: str) -> User:
    user = db.scalar(select(User).where(func.lower(User.email) == normalise_email(email)))
    # verify_password does equal work whether or not the user exists.
    valid = security.verify_password(user.password_hash if user else None, password)
    if not user or not valid:
        raise ApiError(401, "invalid_credentials", "Email or password is incorrect.")
    if user.status != "ACTIVE":
        raise ApiError(403, "account_inactive", "This account is not active.")
    if security.password_needs_rehash(user.password_hash):  # type: ignore[arg-type]
        user.password_hash = security.hash_password(password)
    return user


def start_session(db: Session, user: User, user_agent: str | None) -> IssuedSession:
    settings = get_settings()
    token, csrf = security.new_token(), security.new_token()
    now = _now()
    expires_at = now + timedelta(days=settings.session_ttl_days)
    db.add(
        UserSession(
            user_id=user.id,
            token_hash=security.hash_token(token),
            csrf_token_hash=security.hash_token(csrf),
            expires_at=expires_at,
            last_seen_at=now,
            user_agent=(user_agent or "")[:255] or None,
        )
    )
    db.commit()
    return IssuedSession(session_token=token, csrf_token=csrf, expires_at=expires_at)


def resolve_session(db: Session, token: str) -> tuple[UserSession, User] | None:
    """Return the live session and its active user, or None."""
    row = db.execute(
        select(UserSession, User)
        .join(User, User.id == UserSession.user_id)
        .where(UserSession.token_hash == security.hash_token(token))
    ).first()
    if row is None:
        return None
    session, user = row
    now = _now()
    if session.revoked_at is not None or session.expires_at <= now or user.status != "ACTIVE":
        return None

    if now - session.last_seen_at >= _TOUCH_INTERVAL:
        ttl = timedelta(days=get_settings().session_ttl_days)
        session.last_seen_at = now
        session.expires_at = now + ttl
        db.commit()
    return session, user


def revoke_session(db: Session, session_id: uuid.UUID) -> None:
    db.execute(
        update(UserSession)
        .where(UserSession.id == session_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=_now())
    )
    db.commit()
