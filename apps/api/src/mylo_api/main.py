from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from mylo_api.config import get_settings
from mylo_api.db.session import engine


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


@app.get("/health")
async def health_check() -> dict[str, str]:
    return {
        "status": "healthy",
        "application": "Get Ready With Mylo",
    }
