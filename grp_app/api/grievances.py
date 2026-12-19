"""Grievances API routes."""

from __future__ import annotations

from grp_app.services.grievances import (
    submit_grievance as submit_grievance_service,
    add_grievance_attachment as add_grievance_attachment_service,
    get_grievance_attachment as get_grievance_attachment_service,
)

from fastapi import APIRouter
from fastapi import HTTPException, Request, Response
from typing import Literal
from grp_app.api.schemas import (
    GrievanceSubmitRequest as GrievanceSubmitRequest,
    GrievanceRecord as GrievanceRecord,
    GrievanceSubmissionResponse as GrievanceSubmissionResponse,
    AttachmentStoredResponse as AttachmentStoredResponse,
    AttachmentRequest as AttachmentRequest,
)
from grp_app.api.dependencies import current_citizen
from grp_app.db.repositories.tickets import (
    list_owned_tickets,
)
import logging

logger = logging.getLogger("uvicorn.error")

router = APIRouter()


@router.post("/api/v1/grievances", response_model=GrievanceSubmissionResponse, tags=["grievances"])
async def submit_grievance(payload: GrievanceSubmitRequest, request: Request, response: Response):
    return await submit_grievance_service(payload, request, response)


@router.get("/api/v1/grievances", response_model=list[GrievanceRecord], tags=["grievances"])
async def list_citizen_grievances(
    request: Request, response: Response, language: Literal["en", "te"] = "en"
):
    response.headers["Cache-Control"] = "no-store"
    try:
        async with request.app.state.db_pool.connection() as connection:
            actor = await current_citizen(connection, request)
            return await list_owned_tickets(connection, actor["user_id"])
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=503, detail="Unable to load grievances") from None


@router.get("/api/v1/grievances/{ticket_id}", response_model=GrievanceRecord, tags=["grievances"])
async def citizen_grievance_detail(ticket_id: int, request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    try:
        async with request.app.state.db_pool.connection() as connection:
            actor = await current_citizen(connection, request)
            rows = await list_owned_tickets(connection, actor["user_id"], ticket_id)
            if not rows:
                raise HTTPException(status_code=404, detail="Grievance not found")
            return rows[0]
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=503, detail="Unable to load grievance") from None


@router.post(
    "/api/v1/grievances/{ticket_id}/attachments",
    response_model=AttachmentStoredResponse,
    tags=["grievances"],
)
async def add_grievance_attachment(
    ticket_id: int, payload: AttachmentRequest, request: Request, response: Response
):
    return await add_grievance_attachment_service(ticket_id, payload, request, response)


@router.get(
    "/api/v1/grievances/{ticket_id}/attachments/{attachment_id}",
    response_class=Response,
    responses={
        200: {
            "description": "Authorized original file",
            "content": {
                media: {"schema": {"type": "string", "format": "binary"}}
                for media in (
                    "audio/webm",
                    "audio/mp4",
                    "audio/wav",
                    "audio/mpeg",
                    "image/jpeg",
                    "image/png",
                    "application/pdf",
                )
            },
        }
    },
    tags=["grievances"],
)
async def get_grievance_attachment(ticket_id: int, attachment_id: int, request: Request):
    return await get_grievance_attachment_service(ticket_id, attachment_id, request)
