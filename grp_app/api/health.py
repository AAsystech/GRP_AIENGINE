"""Health API routes."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi import HTTPException, Request
from grp_app.db.connection import check_schema

router = APIRouter()


@router.get("/health/live", tags=["health"])
def live():
    return {"status": "alive"}


@router.get("/health/ready", tags=["health"])
async def ready(request: Request):
    try:
        await check_schema(request.app.state.db_pool)
    except Exception:
        raise HTTPException(
            status_code=503, detail="Database or schema readiness unavailable"
        ) from None
    return {"status": "ready", "database": "ready"}


@router.get("/health/workers", tags=["health"])
def grievance_worker_health(request: Request):
    if not request.app.state.worker.healthy:
        raise HTTPException(status_code=503, detail="Integrated worker is unavailable")
    return {"status": "ready"}
