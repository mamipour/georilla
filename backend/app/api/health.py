from fastapi import APIRouter
from fastapi.responses import JSONResponse

from backend.app.config import settings
from backend.app.db import database_ready

router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live")
def live() -> dict:
    """Liveness — always 200 if the process is up."""
    return {"status": "ok", "fixture_mode": settings.fixture_mode}


@router.get("/ready")
def ready() -> JSONResponse:
    """Readiness — 200 when the DB is reachable and migrated, 503 otherwise."""
    try:
        revision = database_ready()
    except Exception as exc:  # DB down, or no alembic_version table
        return JSONResponse(status_code=503, content={"status": "unavailable", "reason": type(exc).__name__})
    return JSONResponse(content={"status": "ok", "db_revision": revision})
