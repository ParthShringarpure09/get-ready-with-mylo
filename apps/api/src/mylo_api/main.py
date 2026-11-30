from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from sqlalchemy import text

from mylo_api.account.routes import router as account_router
from mylo_api.assistant.routes import router as assistant_router
from mylo_api.auth.routes import router as auth_router
from mylo_api.captures.routes import router as capture_router
from mylo_api.config import Settings, get_settings
from mylo_api.core.errors import install_error_handlers
from mylo_api.core.logs import configure_logging
from mylo_api.core.middleware import RequestContextMiddleware, SecurityHeadersMiddleware
from mylo_api.db.session import engine
from mylo_api.guide.routes import router as guide_router
from mylo_api.receipts.routes import router as receipts_router
from mylo_api.search.routes import router as search_router
from mylo_api.stylist.chat_routes import router as stylist_chat_router
from mylo_api.stylist.routes import router as stylist_router
from mylo_api.wardrobe.routes import router as wardrobe_router

API_PREFIX = "/api/v1"


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    yield
    engine.dispose()


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()  # validates configuration: fail fast
    configure_logging(settings.log_level, settings.json_logs)
    docs = settings.docs_enabled
    app = FastAPI(
        title="Get Ready With Mylo API",
        description="Backend API for Get Ready With Mylo.",
        version="0.1.0",
        lifespan=lifespan,
        # Off in production: the schema is a map of every route.
        docs_url="/docs" if docs else None,
        redoc_url="/redoc" if docs else None,
        openapi_url="/openapi.json" if docs else None,
    )

    install_error_handlers(app)
    app.include_router(auth_router, prefix=API_PREFIX)
    app.include_router(account_router, prefix=API_PREFIX)
    app.include_router(wardrobe_router, prefix=API_PREFIX)
    app.include_router(capture_router, prefix=API_PREFIX)
    app.include_router(search_router, prefix=API_PREFIX)
    app.include_router(assistant_router, prefix=API_PREFIX)
    app.include_router(receipts_router, prefix=API_PREFIX)
    app.include_router(guide_router, prefix=API_PREFIX)
    app.include_router(stylist_router, prefix=API_PREFIX)
    app.include_router(stylist_chat_router, prefix=API_PREFIX)

    # Added last = outermost. Security headers wrap everything, including
    # the 500 response the request-context middleware writes for a crash.
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(SecurityHeadersMiddleware, hsts=settings.environment == "production")

    @app.get("/health")
    async def health_check() -> dict[str, str]:
        """Liveness: the process is up. Does not touch the database."""
        return {
            "status": "healthy",
            "application": "Get Ready With Mylo",
        }

    @app.get("/health/ready")
    def readiness() -> JSONResponse:
        """Readiness: the database answers. Load balancers route traffic
        only to instances that pass."""
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
        except Exception:  # noqa: BLE001
            return JSONResponse(status_code=503, content={"status": "unavailable"})
        return JSONResponse(content={"status": "ready"})

    return app


app = create_app()
