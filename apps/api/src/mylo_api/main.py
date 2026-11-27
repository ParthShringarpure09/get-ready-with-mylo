from fastapi import FastAPI

app = FastAPI(
    title="Get Ready With Mylo API",
    description="Backend API for Get Ready With Mylo.",
    version="0.1.0",
)


@app.get("/health")
async def health_check() -> dict[str, str]:
    return {
        "status": "healthy",
        "application": "Get Ready With Mylo",
    }
