"""Staff API routes."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi import HTTPException, Request, Response
from grp_app.api.schemas import StaffDashboard as StaffDashboard
from grp_app.api.dependencies import current_employee
from grp_app.db.repositories.assignments import assigned_case, dashboard
import logging

logger = logging.getLogger("uvicorn.error")

router = APIRouter()


@router.get("/api/v1/staff/dashboard", response_model=StaffDashboard, tags=["staff"])
async def staff_dashboard(request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    try:
        async with request.app.state.db_pool.connection() as connection:
            principal = await current_employee(connection, request)
            result = await dashboard(connection, principal["user_id"])
            if result is None:
                raise HTTPException(status_code=403, detail="Access is not permitted")
            return result
    except HTTPException:
        raise
    except Exception:
        logger.warning("identity operation=staff_dashboard category=authorization_unavailable")
        raise HTTPException(status_code=503, detail="Unable to complete the request") from None


@router.get("/api/v1/staff/cases/{ticket_id}", tags=["staff"])
async def staff_case_detail(ticket_id: int, request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    try:
        async with request.app.state.db_pool.connection() as connection:
            principal = await current_employee(connection, request)
            case = await assigned_case(connection, principal["user_id"], ticket_id)
        if case is None:
            raise HTTPException(status_code=404, detail="Case is unavailable")
        return case
    except HTTPException:
        raise
    except Exception:
        logger.warning("grievance operation=staff_case_detail category=database_unavailable")
        raise HTTPException(status_code=503, detail="Unable to load this case") from None
