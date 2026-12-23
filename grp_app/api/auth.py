"""Auth API routes."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi import HTTPException, Request, Response
from grp_app.api.schemas import (
    LoginChallengeRequest as LoginChallengeRequest,
    ChallengeResponse as ChallengeResponse,
    LoginChallengeResponse as LoginChallengeResponse,
    LoginResponse as LoginResponse,
    RegistrationResponse as RegistrationResponse,
    RegistrationVerifyRequest as RegistrationVerifyRequest,
    LoginVerifyRequest as LoginVerifyRequest,
    EmailVerifyRequest as EmailVerifyRequest,
)
from grp_app.api.dependencies import current_citizen, request_session_digest
from grp_app.auth.login import InvalidLogin, LoginService
from grp_app.auth.dev_employee import try_development_login
from grp_app.auth.registration import RegistrationService
from grp_app.db.repositories.identity import revoke_session
from grp_app.db.repositories.challenges import RateLimited
from grp_app.identity_contracts import RegistrationRequest
import uuid
from grp_app.api.dependencies import check_identity_origin
import logging

logger = logging.getLogger("uvicorn.error")

router = APIRouter()


@router.post(
    "/api/v1/identity/registration/challenges", response_model=ChallengeResponse, tags=["identity"]
)
async def registration_challenge(
    profile: RegistrationRequest, request: Request, response: Response
):
    check_identity_origin(request)
    response.headers["Cache-Control"] = "no-store"
    try:
        service = RegistrationService(
            request.app.state.db_pool, request.app.state.otp_provider, request.app.state.config
        )
        challenge = await service.begin_registration(
            profile, request.client.host if request.client else "unknown"
        )
        return {"challenge_id": str(challenge)}
    except RateLimited:
        raise HTTPException(status_code=429, detail="Unable to complete the request") from None
    except InvalidLogin:
        raise HTTPException(
            status_code=400,
            detail="Unable to complete the request",
            headers={"Cache-Control": "no-store"},
        ) from None
    except Exception:
        correlation = uuid.uuid4()
        logger.warning(
            "identity correlation_id=%s operation=registration_challenge category=unavailable",
            correlation,
        )
        raise HTTPException(
            status_code=503,
            detail="Unable to complete the request",
            headers={"Cache-Control": "no-store", "X-Correlation-ID": str(correlation)},
        ) from None


@router.post(
    "/api/v1/identity/registration/verify", response_model=RegistrationResponse, tags=["identity"]
)
async def registration_verify(
    payload: RegistrationVerifyRequest, request: Request, response: Response
):
    check_identity_origin(request)
    response.headers["Cache-Control"] = "no-store"
    try:
        service = RegistrationService(
            request.app.state.db_pool, request.app.state.otp_provider, request.app.state.config
        )
        await service.complete_registration(payload.challenge_id, payload.profile, payload.otp)
        return {"status": "registered", "next_step": "sign_in"}
    except InvalidLogin:
        raise HTTPException(status_code=400, detail="Unable to complete the request") from None
    except Exception:
        raise HTTPException(status_code=503, detail="Unable to complete the request") from None


@router.post(
    "/api/v1/identity/login/challenges",
    response_model=LoginChallengeResponse,
    response_model_exclude_none=True,
    tags=["identity"],
)
async def login_challenge(payload: LoginChallengeRequest, request: Request, response: Response):
    check_identity_origin(request)
    response.headers["Cache-Control"] = "no-store"
    try:
        token = await try_development_login(request, payload.contact)
        if token is not None:
            response.set_cookie(
                "grp_session",
                token,
                max_age=8 * 3600,
                httponly=True,
                secure=False,
                samesite="strict",
                path="/",
            )
            return {"status": "authenticated", "landing": "officer"}
        service = LoginService(
            request.app.state.db_pool, request.app.state.otp_provider, request.app.state.config
        )
        challenge = await service.begin(
            payload.contact, request.client.host if request.client else "unknown"
        )
        return {"challenge_id": str(challenge)}
    except RateLimited:
        raise HTTPException(status_code=429, detail="Unable to complete the request") from None
    except InvalidLogin:
        raise HTTPException(status_code=400, detail="Unable to complete the request") from None
    except Exception:
        raise HTTPException(status_code=503, detail="Unable to complete the request") from None


@router.post("/api/v1/identity/login/verify", response_model=LoginResponse, tags=["identity"])
async def login_verify(payload: LoginVerifyRequest, request: Request, response: Response):
    check_identity_origin(request)
    try:
        service = LoginService(
            request.app.state.db_pool, request.app.state.otp_provider, request.app.state.config
        )
        token, landing = await service.verify(payload.challenge_id, payload.contact, payload.otp)
        response.set_cookie(
            "grp_session",
            token,
            max_age=8 * 3600,
            httponly=True,
            secure=request.app.state.config.app_env != "development",
            samesite="strict",
            path="/",
        )
        response.headers["Cache-Control"] = "no-store"
        return {"status": "authenticated", "landing": landing}
    except InvalidLogin:
        raise HTTPException(
            status_code=400,
            detail="Unable to complete the request",
            headers={"Cache-Control": "no-store"},
        ) from None
    except Exception:
        correlation = uuid.uuid4()
        logger.warning(
            "identity correlation_id=%s operation=login_verify category=unavailable", correlation
        )
        raise HTTPException(
            status_code=503,
            detail="Unable to complete the request",
            headers={"Cache-Control": "no-store", "X-Correlation-ID": str(correlation)},
        ) from None


@router.post(
    "/api/v1/identity/email/challenges", response_model=ChallengeResponse, tags=["identity"]
)
async def email_challenge(request: Request, response: Response):
    check_identity_origin(request)
    response.headers["Cache-Control"] = "no-store"
    try:
        session = request_session_digest(request)
        async with request.app.state.db_pool.connection() as connection:
            principal = await current_citizen(connection, request)
        service = LoginService(
            request.app.state.db_pool, request.app.state.otp_provider, request.app.state.config
        )
        challenge = await service.begin_email(
            principal["user_id"], session, request.client.host if request.client else "unknown"
        )
        return {"challenge_id": str(challenge)}
    except RateLimited:
        raise HTTPException(status_code=429, detail="Unable to complete the request") from None
    except (ValueError, InvalidLogin):
        raise HTTPException(status_code=400, detail="Unable to complete the request") from None
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=503, detail="Unable to complete the request") from None


@router.post("/api/v1/identity/email/verify", tags=["identity"])
async def email_verify(payload: EmailVerifyRequest, request: Request, response: Response):
    check_identity_origin(request)
    response.headers["Cache-Control"] = "no-store"
    try:
        session = request_session_digest(request)
        async with request.app.state.db_pool.connection() as connection:
            principal = await current_citizen(connection, request)
        service = LoginService(
            request.app.state.db_pool, request.app.state.otp_provider, request.app.state.config
        )
        await service.verify_email(principal["user_id"], session, payload.challenge_id, payload.otp)
        return {"status": "verified"}
    except (ValueError, InvalidLogin):
        raise HTTPException(status_code=400, detail="Unable to complete the request") from None
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=503, detail="Unable to complete the request") from None


@router.post("/api/v1/identity/logout", tags=["identity"])
async def identity_logout(request: Request, response: Response):
    check_identity_origin(request)
    try:
        token = request.cookies.get("grp_session")
        if token:
            try:
                digest = request_session_digest(request)
            except (ValueError, UnicodeError):
                digest = None
            if digest is not None:
                async with request.app.state.db_pool.connection() as connection:
                    await revoke_session(connection, digest)
        response.delete_cookie(
            "grp_session",
            path="/",
            httponly=True,
            samesite="strict",
            secure=request.app.state.config.app_env != "development",
        )
        response.headers["Cache-Control"] = "no-store"
        return {"status": "signed_out"}
    except Exception:
        raise HTTPException(status_code=503, detail="Unable to sign out") from None
