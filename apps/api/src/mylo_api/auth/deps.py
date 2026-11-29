"""Request dependencies: who is calling, and is this write CSRF-safe.

Identity comes ONLY from the session cookie. No route reads a user id from
the request body, path or query as proof of who the caller is.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import APIKeyCookie, APIKeyHeader
from sqlalchemy.orm import Session

from mylo_api.auth import service
from mylo_api.config import get_settings
from mylo_api.core import security
from mylo_api.core.errors import ApiError
from mylo_api.db.session import get_db
from mylo_api.models.session import UserSession
from mylo_api.models.user import User

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}

DbSession = Annotated[Session, Depends(get_db)]

# Declared as security schemes only so the interactive docs (/docs) show an
# "Authorize" button. Validation is done in get_auth below, not by these.
_session_cookie_scheme = APIKeyCookie(
    name="mylo_session",
    auto_error=False,
    description="Set automatically by POST /auth/login in the same browser.",
)
_csrf_header_scheme = APIKeyHeader(
    name="X-CSRF-Token",
    auto_error=False,
    description="Paste `csrf_token` from the POST /auth/login response. "
    "Needed for POST, PATCH and DELETE.",
)


@dataclass(frozen=True)
class AuthContext:
    user: User
    session: UserSession


def get_auth(
    request: Request,
    db: DbSession,
    _cookie: Annotated[str | None, Depends(_session_cookie_scheme)] = None,
    _csrf: Annotated[str | None, Depends(_csrf_header_scheme)] = None,
) -> AuthContext:
    settings = get_settings()
    token = request.cookies.get(settings.session_cookie_name)
    resolved = service.resolve_session(db, token) if token else None
    if resolved is None:
        raise ApiError(401, "unauthenticated", "Sign in to continue.")
    session, user = resolved

    # CSRF: every state-changing request must echo the CSRF token (readable
    # cookie set at login) in a header. A cross-site form can send the
    # session cookie but cannot read or set this header.
    if request.method in UNSAFE_METHODS:
        header = request.headers.get(settings.csrf_header_name)
        if not header or not security.tokens_match(header, session.csrf_token_hash):
            raise ApiError(403, "csrf_failed", "Missing or invalid CSRF token.")

    return AuthContext(user=user, session=session)


Auth = Annotated[AuthContext, Depends(get_auth)]
