"""Profile and language transaction coordination."""

from __future__ import annotations

from fastapi import HTTPException, Request, Response
from grp_app.api.schemas import LanguageUpdate as LanguageUpdate
from grp_app.api.dependencies import current_citizen, current_identity
from grp_app.auth.login import LoginService
from grp_app.db.repositories.identity import citizen_profile, update_language, update_profile
from grp_app.identity_contracts import ProfileUpdate
from grp_app.api.dependencies import check_identity_origin


async def identity_profile(request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    try:
        async with request.app.state.db_pool.connection() as connection:
            principal = await current_citizen(connection, request)
            row = await citizen_profile(connection, principal["user_id"])
            if row:
                service = LoginService(
                    request.app.state.db_pool,
                    request.app.state.otp_provider,
                    request.app.state.config,
                )
                verified = await service.email_is_verified(
                    connection, principal["user_id"], row["email"]
                )
        if not row:
            raise HTTPException(status_code=401, detail="Authentication required")
        return dict(row, email_verified=verified)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=503, detail="Unable to retrieve profile") from None


async def identity_update_language(payload: LanguageUpdate, request: Request, response: Response):
    check_identity_origin(request)
    response.headers["Cache-Control"] = "no-store"
    try:
        async with request.app.state.db_pool.connection() as connection:
            async with connection.transaction():
                principal = await current_identity(connection, request)
                await update_language(connection, principal["user_id"], payload.language)
        return {"status": "updated", "preferred_language": payload.language}
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            status_code=503, detail="Unable to update language preference"
        ) from None


async def identity_update_profile(profile: ProfileUpdate, request: Request, response: Response):
    check_identity_origin(request)
    response.headers["Cache-Control"] = "no-store"
    try:
        async with request.app.state.db_pool.connection() as connection:
            async with connection.transaction():
                principal = await current_citizen(connection, request)
                await update_profile(connection, principal["user_id"], profile.model_dump())
        return {"status": "updated"}
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=503, detail="Unable to update profile") from None
