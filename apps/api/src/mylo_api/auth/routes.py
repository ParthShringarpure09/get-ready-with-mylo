"""/auth/* and /me/* routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select

from mylo_api.auth import service
from mylo_api.auth.deps import Auth, DbSession
from mylo_api.auth.schemas import (
    LoginOut,
    LoginRequest,
    MeOut,
    ProfileOut,
    RegisterRequest,
    UserOut,
)
from mylo_api.config import get_settings
from mylo_api.core.errors import ApiError
from mylo_api.core.rate_limit import login_limiter
from mylo_api.models.profile import UserProfile

router = APIRouter(tags=["auth"])


def _client_ip(request: Request) -> str:
    """The caller's address for throttling. See Settings.trusted_proxy_hops."""
    hops = get_settings().trusted_proxy_hops
    if hops > 0:
        forwarded = request.headers.get("x-forwarded-for", "")
        parts = [p.strip() for p in forwarded.split(",") if p.strip()]
        if len(parts) >= hops:
            return parts[-hops]
    return request.client.host if request.client else "unknown"


def _throttle(request: Request, email: str | None) -> None:
    s = get_settings()
    ip_ok = login_limiter.hit(
        f"ip:{_client_ip(request)}", s.login_max_attempts_per_ip, s.login_window_seconds
    )
    email_ok = (
        login_limiter.hit(
            f"email:{email.lower()}", s.login_max_attempts_per_email, s.login_window_seconds
        )
        if email
        else True
    )
    if not (ip_ok and email_ok):
        raise ApiError(429, "too_many_attempts", "Too many attempts. Try again later.")


def _set_cookies(response: Response, issued: service.IssuedSession) -> None:
    s = get_settings()
    max_age = s.session_ttl_days * 24 * 3600
    response.set_cookie(
        s.session_cookie_name,
        issued.session_token,
        max_age=max_age,
        httponly=True,
        secure=s.cookie_secure,
        samesite="lax",
        path="/",
    )
    # Readable by the frontend's JavaScript so it can echo it in the header.
    response.set_cookie(
        s.csrf_cookie_name,
        issued.csrf_token,
        max_age=max_age,
        httponly=False,
        secure=s.cookie_secure,
        samesite="lax",
        path="/",
    )


def _clear_cookies(response: Response) -> None:
    s = get_settings()
    for name in (s.session_cookie_name, s.csrf_cookie_name):
        response.delete_cookie(name, path="/", secure=s.cookie_secure, samesite="lax")


@router.post("/auth/register", status_code=status.HTTP_201_CREATED, response_model=UserOut)
def register(body: RegisterRequest, request: Request, db: DbSession) -> Any:
    _throttle(request, None)
    return service.register(db, body.email, body.password)


@router.post("/auth/login", response_model=LoginOut)
def login(body: LoginRequest, request: Request, response: Response, db: DbSession) -> Any:
    _throttle(request, body.email)
    user = service.authenticate(db, body.email, body.password)
    issued = service.start_session(db, user, request.headers.get("user-agent"))
    _set_cookies(response, issued)
    return LoginOut(user=UserOut.model_validate(user), csrf_token=issued.csrf_token)


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(auth: Auth, db: DbSession, response: Response) -> Response:
    service.revoke_session(db, auth.session.id)
    _clear_cookies(response)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.get("/auth/me", response_model=MeOut)
def me(auth: Auth) -> Any:
    profile = auth.user.profile
    return MeOut(
        user=UserOut.model_validate(auth.user),
        profile=ProfileOut.model_validate(profile) if profile else None,
    )


class ProfilePatch(BaseModel):
    locale: str | None = Field(default=None, min_length=2, max_length=20)
    style_preferences: dict[str, Any] | None = None
    sizing_preferences: dict[str, Any] | None = None
    settings: dict[str, Any] | None = None


@router.get("/me/profile", response_model=ProfileOut, tags=["profile"])
def get_profile(auth: Auth, db: DbSession) -> Any:
    return _own_profile(db, auth)


@router.patch("/me/profile", response_model=ProfileOut, tags=["profile"])
def patch_profile(body: ProfilePatch, auth: Auth, db: DbSession) -> Any:
    profile = _own_profile(db, auth)
    for field, value in body.model_dump(exclude_unset=True).items():
        if field in ("locale", "settings") and value is None:
            raise ApiError(422, "validation_error", f"{field} cannot be null.")
        setattr(profile, field, value)
    db.commit()
    db.refresh(profile)
    return profile


def _own_profile(db: DbSession, auth: Auth) -> UserProfile:
    profile = db.scalar(select(UserProfile).where(UserProfile.user_id == auth.user.id))
    if profile is None:  # users created before Phase 2 may have no profile yet
        profile = UserProfile(user_id=auth.user.id, locale=service.DEFAULT_LOCALE, settings={})
        db.add(profile)
        db.commit()
        db.refresh(profile)
    return profile
