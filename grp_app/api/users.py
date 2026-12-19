"""Users API routes."""

from __future__ import annotations

from grp_app.services.users import (
    identity_profile as identity_profile_service,
    identity_update_language as identity_update_language_service,
    identity_update_profile as identity_update_profile_service,
)

from fastapi import APIRouter
from fastapi import HTTPException, Request, Response
from grp_app.api.schemas import (
    ApplicationAccess as ApplicationAccess,
    LanguageUpdate as LanguageUpdate,
)
from grp_app.api.dependencies import current_identity
from grp_app.identity_contracts import ProfileUpdate
import logging

logger = logging.getLogger("uvicorn.error")

router = APIRouter()


@router.get("/api/v1/identity/me", tags=["identity"])
async def identity_profile(request: Request, response: Response):
    return await identity_profile_service(request, response)


@router.get("/api/v1/identity/access", response_model=ApplicationAccess, tags=["identity"])
async def identity_access(request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    try:
        async with request.app.state.db_pool.connection() as connection:
            principal = await current_identity(connection, request)
            roles = [principal["type_code"]]
            if principal["role_code"]:
                roles.append(principal["role_code"])
            return {"roles": roles, "permissions": []}
    except (ValueError, UnicodeError):
        raise HTTPException(status_code=401, detail="Authentication required") from None
    except HTTPException:
        raise
    except Exception:
        logger.warning("identity operation=application_access category=authorization_unavailable")
        raise HTTPException(status_code=503, detail="Unable to complete the request") from None


@router.post("/api/v1/identity/language", tags=["identity"])
async def identity_update_language(payload: LanguageUpdate, request: Request, response: Response):
    return await identity_update_language_service(payload, request, response)


@router.post("/api/v1/identity/me", tags=["identity"])
async def identity_update_profile(profile: ProfileUpdate, request: Request, response: Response):
    return await identity_update_profile_service(profile, request, response)
