"""DELETE /me (delete my account) and GET /me/export (download my data)."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Request, Response, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from mylo_api.account import service
from mylo_api.auth.deps import Auth, DbSession
from mylo_api.auth.routes import _clear_cookies, _throttle
from mylo_api.core.errors import ApiError
from mylo_api.core.rate_limit import SlidingWindowLimiter
from mylo_api.media.storage import StorageDep

router = APIRouter(tags=["account"])

# Exports read every photo; one per user per 10 minutes is plenty.
export_limiter = SlidingWindowLimiter()
EXPORTS_PER_WINDOW = 1
EXPORT_WINDOW_SECONDS = 10 * 60


class DeleteAccountIn(BaseModel):
    password: str = Field(min_length=1, max_length=256)


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
def delete_my_account(
    body: DeleteAccountIn,
    request: Request,
    response: Response,
    auth: Auth,
    db: DbSession,
    storage: StorageDep,
) -> Response:
    """Permanently delete the account, every garment, photo and generated
    image. Needs the current password. Cannot be undone."""
    _throttle(request, auth.user.email)  # same limits as login: no password guessing here
    service.delete_account(db, storage, auth.user, body.password)
    _clear_cookies(response)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.get(
    "/me/export",
    response_class=StreamingResponse,
    responses={200: {"content": {"application/zip": {}}}},
)
def export_my_data(auth: Auth, db: DbSession, storage: StorageDep) -> StreamingResponse:
    """A zip of everything stored about you: account, wardrobe, captures,
    jobs, and your photos and generated images."""
    if not export_limiter.hit(str(auth.user.id), EXPORTS_PER_WINDOW, EXPORT_WINDOW_SECONDS):
        raise ApiError(429, "export_rate_limited", "You can export once every 10 minutes.")
    archive = service.build_export(db, storage, auth.user)
    filename = f"mylo-export-{datetime.now(UTC):%Y%m%d}.zip"
    return StreamingResponse(
        service.iter_file(archive),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
