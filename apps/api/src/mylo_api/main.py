from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from mylo_api.auth.routes import router as auth_router
from mylo_api.captures.routes import router as capture_router
from mylo_api.config import get_settings
from mylo_api.core.errors import install_error_handlers
from mylo_api.db.session import engine
from mylo_api.search.routes import router as search_router
from mylo_api.wardrobe.routes import router as wardrobe_router

API_PREFIX = "/api/v1"


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    get_settings()  # validate required configuration eagerly, fail fast if missing
    yield
    engine.dispose()


app = FastAPI(
    title="Get Ready With Mylo API",
    description="Backend API for Get Ready With Mylo.",
    version="0.1.0",
    lifespan=lifespan,
)

install_error_handlers(app)
app.include_router(auth_router, prefix=API_PREFIX)
app.include_router(wardrobe_router, prefix=API_PREFIX)
app.include_router(capture_router, prefix=API_PREFIX)
app.include_router(search_router, prefix=API_PREFIX)


@app.get("/health")
async def health_check() -> dict[str, str]:
    return {
        "status": "healthy",
        "application": "Get Ready With Mylo",
    }
