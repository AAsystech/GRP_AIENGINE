from __future__ import annotations

from contextlib import AsyncExitStack, asynccontextmanager
import asyncio

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.responses import JSONResponse
import httpx
from typing import Literal
import hashlib
import json
import logging
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from grp_app.api.body_limit import BodyLimitMiddleware
from grp_app.auth.login import InvalidLogin, LoginService
from grp_app.auth.dev_employee import reauthorize_development_session, try_development_login
from grp_app.auth.registration import RegistrationService
from grp_app.config import AppConfig
from grp_app.db.connection import check_schema, create_pool
from grp_app.db.repositories.assignments import assigned_case, dashboard
from grp_app.db.repositories.routing import RoutingPersistence
from grp_app.db.repositories.geography import (
    ancestors,
    child_areas,
    search_locations,
    service_countries,
    unique_service_country,
)
from grp_app.db.repositories.identity import (
    citizen_profile,
    revoke_session,
    session_principal,
    update_language,
    update_profile,
)
from grp_app.db.repositories import challenges
from grp_app.db.repositories.challenges import RateLimited
from grp_app.db.repositories.tickets import (
    IdempotencyConflict,
    add_evidence,
    authorized_attachment,
    list_owned_tickets,
    owns_ticket,
    register_submission,
)
from grp_app.storage.local import LocalStorage, StorageError
from grp_app.storage.service import (
    AudioValidationUnavailable,
    InvalidRecording,
    save_audio,
    save_evidence,
)
from grp_app.tools.registry import ControlledTools
from grp_app.workers.checkpoints import CheckpointFactory
from grp_app.workers.runtime import IntegratedWorker
from grp_app.workers.authorization import SyntheticRunSelector
from grp_app.workers.execution import SupervisorExecutor
from grp_app.agents.registry import Stage2Registry
from grp_app.identity_contracts import (
    ProfileUpdate,
    RegistrationRequest,
    normalize_email,
    normalize_mobile,
    session_digest,
)
from grp_app.providers.msg91 import AsyncMsg91
from grp_app.providers.openrouter import AsyncOpenRouter, SyntheticFixturePolicy
import base64
import uuid

logger = logging.getLogger("uvicorn.error")
try:
    settings = AppConfig()
except (ValueError, TypeError):
    raise RuntimeError("Invalid backend configuration") from None


@asynccontextmanager
async def lifespan(application: FastAPI):
    # HTTPX's informational request log includes complete query strings, which
    # can expose provider generation identifiers. Diagnostics use sanitized logs.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    try:
        config = settings
        pool = create_pool(config.psycopg_database_url)
    except (ValueError, TypeError):
        raise RuntimeError("Invalid backend configuration") from None
    async with AsyncExitStack() as resources:
        resources.push_async_callback(pool.close)
        await pool.open()
        application.state.config = config
        application.state.db_pool = pool
        application.state.tools = ControlledTools(pool)
        application.state.checkpoints = CheckpointFactory(pool)
        application.state.routing = RoutingPersistence(pool)
        application.state.http_client = httpx.AsyncClient(
            timeout=httpx.Timeout(20.0), follow_redirects=False
        )
        resources.push_async_callback(application.state.http_client.aclose)
        application.state.msg91 = AsyncMsg91(
            application.state.http_client,
            config.msg91_auth_key.get_secret_value(),
            config.msg91_widget_id,
        )
        synthetic_policy = SyntheticFixturePolicy(
            base64.b64decode(config.identity_binding_hmac_key.get_secret_value(), altchars=b"-_")
        )
        application.state.openrouter = AsyncOpenRouter(
            application.state.http_client,
            config.openrouter_api_key.get_secret_value(),
            config.openrouter_reasoning_model,
            config.openrouter_stt_model,
            synthetic_policy,
            reasoning_provider=config.openrouter_reasoning_provider,
        )
        application.state.agents = Stage2Registry(
            application.state.openrouter, application.state.tools
        )
        application.state.file_storage = LocalStorage()
        application.state.executor = SupervisorExecutor(
            pool,
            synthetic_policy,
            application.state.agents,
            application.state.routing,
            application.state.file_storage,
        )
        application.state.audio_validation = asyncio.Semaphore(1)
        application.state.worker = IntegratedWorker(
            pool,
            application.state.checkpoints,
            application.state.executor,
            candidate_selector=SyntheticRunSelector(
                pool, synthetic_policy, application.state.file_storage
            ),
        )
        resources.push_async_callback(application.state.worker.stop)
        application.state.worker.start()
        yield


app = FastAPI(title="GRP Application API", version="0.1.0", lifespan=lifespan)
app.add_middleware(BodyLimitMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        origin.strip() for origin in settings.cors_allowed_origins.split(",") if origin.strip()
    ],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
    allow_credentials=True,
)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    # FastAPI's default validation response can echo the submitted OTP and profile.
    # The ASGI path is independent of the untrusted Host header.
    path = request.scope["path"]
    if path.startswith("/api/v1/identity/"):
        if path == "/api/v1/identity/registration/challenges":
            allowed = {
                "first_name",
                "last_name",
                "mobile",
                "email",
                "country_id",
                "state_area_id",
                "district_area_id",
                "sub_district_area_id",
                "local_body_area_id",
                "city_area_id",
                "address_line1",
                "address_line2",
                "postal_code",
                "language",
            }
            fields = sorted(
                {
                    err["loc"][1]
                    for err in exc.errors()
                    if len(err.get("loc", ())) == 2
                    and err["loc"][0] == "body"
                    and err["loc"][1] in allowed
                }
            )
            return JSONResponse(
                status_code=422,
                content={"detail": "Invalid request", "fields": fields},
                headers={"Cache-Control": "no-store"},
            )
        if path.endswith("/verify"):
            try:
                await audit_invalid_identity_input(request)
            except RateLimited:
                return JSONResponse(
                    status_code=429,
                    content={"detail": "Unable to complete the request"},
                    headers={"Cache-Control": "no-store"},
                )
            except Exception:
                return JSONResponse(
                    status_code=503,
                    content={"detail": "Unable to complete the request"},
                    headers={"Cache-Control": "no-store"},
                )
        return JSONResponse(
            status_code=422,
            content={"detail": "Invalid request"},
            headers={"Cache-Control": "no-store"},
        )
    if path.startswith("/api/v1/grievances") or path.startswith("/api/v1/ai/"):
        return JSONResponse(
            status_code=422,
            content={"detail": "Invalid request"},
            headers={"Cache-Control": "no-store"},
        )
    if path.startswith("/api/v1/admin/"):
        return JSONResponse(
            status_code=422,
            content={"detail": "Invalid request"},
            headers={"Cache-Control": "no-store"},
        )
    if path.startswith("/api/v1/staff/"):
        return JSONResponse(
            status_code=422,
            content={"detail": "Invalid request"},
            headers={"Cache-Control": "no-store"},
        )
    return await request_validation_exception_handler(request, exc)


async def audit_invalid_identity_input(request: Request) -> None:
    service = LoginService(
        request.app.state.db_pool, request.app.state.msg91, request.app.state.config
    )
    ip = request.client.host if request.client else "unknown"
    async with request.app.state.db_pool.connection() as connection:
        async with connection.transaction():
            await challenges.reserve_issue(
                connection, service._digest("invalid-input", ip), service._digest("ip", ip)
            )
            await challenges.audit_invalid_input(connection, uuid.uuid4())


class CountryOption(BaseModel):
    id: int
    code: str
    label: str


class AreaOption(BaseModel):
    id: int
    country_id: int
    parent_id: int | None
    kind: str
    label: str


class LoginChallengeRequest(BaseModel):
    contact: str = Field(min_length=3, max_length=320)


class ChallengeResponse(BaseModel):
    challenge_id: uuid.UUID


class LoginChallengeResponse(BaseModel):
    challenge_id: uuid.UUID | None = None
    status: Literal["authenticated"] | None = None
    landing: Literal["officer"] | None = None


class LoginResponse(BaseModel):
    status: Literal["authenticated"]
    landing: Literal["citizen", "officer", "administrator"]


class RegistrationResponse(BaseModel):
    status: Literal["registered"]
    next_step: Literal["sign_in"]


class RegistrationVerifyRequest(BaseModel):
    challenge_id: uuid.UUID
    profile: RegistrationRequest
    otp: str = Field(min_length=4, max_length=9, repr=False)


class LoginVerifyRequest(BaseModel):
    challenge_id: uuid.UUID
    contact: str = Field(min_length=3, max_length=320)
    otp: str = Field(min_length=4, max_length=9, repr=False)


class EmailVerifyRequest(BaseModel):
    challenge_id: uuid.UUID
    otp: str = Field(min_length=4, max_length=9, repr=False)


class StaffVerificationRequest(BaseModel):
    contact: str = Field(min_length=3, max_length=320)


class StaffVerificationCompleteRequest(BaseModel):
    challenge_id: uuid.UUID
    contact: str = Field(min_length=3, max_length=320)
    otp: str = Field(min_length=4, max_length=9, repr=False)


class StaffProvisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    mobile: str
    official_email: str
    employee_number: str = Field(min_length=1, max_length=100)
    designation_role_id: int = Field(gt=0)
    department_id: int = Field(gt=0)
    application_role: Literal["OFFICER", "SUPERVISOR"]
    jurisdiction_area_ids: list[int] = Field(min_length=1, max_length=20)

    @field_validator("mobile")
    @classmethod
    def mobile_format(cls, value: str) -> str:
        return normalize_mobile(value)

    @field_validator("official_email")
    @classmethod
    def email_format(cls, value: str) -> str:
        return normalize_email(value)

    @field_validator("jurisdiction_area_ids")
    @classmethod
    def unique_jurisdictions(cls, value: list[int]) -> list[int]:
        if any(area_id < 1 for area_id in value) or len(value) != len(set(value)):
            raise ValueError("Invalid jurisdiction")
        return value


class AdminStaffOption(BaseModel):
    option_type: Literal["DEPARTMENT", "DESIGNATION"]
    option_id: int
    label: str


class AdminStaffOptions(BaseModel):
    departments: list[AdminStaffOption]
    designations: list[AdminStaffOption]


class GrievanceAttachmentUpload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_name: str = Field(min_length=1, max_length=255)
    content_type: Literal["image/jpeg", "image/png", "application/pdf"]
    content_base64: str = Field(min_length=8, max_length=13_400_000, repr=False)

    @field_validator("file_name")
    @classmethod
    def safe_filename(cls, value: str) -> str:
        if (
            value in {".", ".."}
            or any(ch in value for ch in "/\\:")
            or any(ord(ch) < 32 for ch in value)
        ):
            raise ValueError("Invalid filename")
        return value


class GrievanceSubmitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    idempotency_key: uuid.UUID
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, min_length=1, max_length=10000)
    audio_base64: str | None = Field(default=None, min_length=8, max_length=13_400_000, repr=False)
    audio_format: Literal["webm", "m4a", "mp4", "wav", "mp3"] | None = None
    language: Literal["en", "te"]
    incident_area_id: int | None = Field(default=None, gt=0)
    location_source: (
        Literal["CITIZEN_TEXT_CONFIRMATION", "CITIZEN_SELECTED", "UNRESOLVED"] | None
    ) = None
    input_mode: Literal["TEXT", "VOICE"] = "TEXT"
    ai_draft_id: uuid.UUID | None = None
    confirmed_summary: str | None = Field(default=None, max_length=2000)
    external_ai_consent: bool = False
    source_channel: Literal["WEB", "MOBILE"]
    attachment: GrievanceAttachmentUpload | None = None

    @model_validator(mode="after")
    def require_one_input(self):
        if self.input_mode == "TEXT" and (
            not self.description or self.audio_base64 is not None or self.audio_format is not None
        ):
            raise ValueError("Text input must contain only a description")
        if self.input_mode == "VOICE" and (
            self.description is not None or self.audio_base64 is None or self.audio_format is None
        ):
            raise ValueError("Voice input must contain a recording")
        return self


class GrievanceRecord(BaseModel):
    ticket_id: int
    ticket_number: str
    title: str | None
    current_status: str
    created_at: datetime
    description: str | None
    language_code: str
    priority: str | None = None
    incident_area_id: int | None
    area_label: str | None
    summary: str | None = None
    department_name: str | None = None
    officer_name: str | None = None
    officer_designation: str | None = None
    officer_public_email: str | None = None
    routing_state: str | None = None
    routing_reason: str | None = None
    status_history: list[dict[str, object]] = Field(default_factory=list)
    processing_status: str | None = None


class GrievanceSubmissionResponse(BaseModel):
    ticket_id: int
    ticket_number: str
    created: bool
    status: str | None
    routing_state: str | None
    attachment_stored: bool


class AttachmentStoredResponse(BaseModel):
    status: Literal["stored"]
    attachment_id: int


class LocationSearchResult(BaseModel):
    area_id: int
    country_id: int
    parent_area_id: int | None
    area_kind: str
    label: str
    parent_path: str
    official_code: str | None


class AttachmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_name: str = Field(min_length=1, max_length=255)
    content_type: Literal["image/jpeg", "image/png", "application/pdf"]
    content_base64: str = Field(min_length=8, max_length=13_400_000, repr=False)

    @field_validator("file_name")
    @classmethod
    def safe_filename(cls, value: str) -> str:
        return GrievanceAttachmentUpload.safe_filename(value)


def _decode_attachment(
    payload: GrievanceAttachmentUpload | AttachmentRequest,
) -> tuple[bytes, bytes]:
    try:
        content = base64.b64decode(payload.content_base64, validate=True)
    except (ValueError, base64.binascii.Error):
        raise HTTPException(status_code=422, detail="Invalid attachment") from None
    if not content or len(content) > 10_000_000:
        raise HTTPException(status_code=413, detail="Attachment is too large")
    valid_signature = {
        "application/pdf": content.startswith(b"%PDF-"),
        "image/png": content.startswith(b"\x89PNG\r\n\x1a\n"),
        "image/jpeg": content.startswith(b"\xff\xd8\xff"),
    }[payload.content_type]
    if not valid_signature:
        raise HTTPException(status_code=422, detail="Attachment type does not match its content")
    return content, hashlib.sha256(content).digest()


def _decode_voice_input(payload: GrievanceSubmitRequest) -> tuple[bytes, str] | None:
    if payload.audio_base64 is None:
        return None
    try:
        content = base64.b64decode(payload.audio_base64, validate=True)
    except (ValueError, base64.binascii.Error):
        raise HTTPException(status_code=422, detail="Invalid recording") from None
    if not content or len(content) > 10_000_000:
        raise HTTPException(status_code=413, detail="Recording is too large")
    content_type = {
        "webm": "audio/webm",
        "m4a": "audio/mp4",
        "mp4": "audio/mp4",
        "wav": "audio/wav",
        "mp3": "audio/mpeg",
    }[payload.audio_format]
    return content, content_type


class ApplicationAccess(BaseModel):
    roles: list[str]
    permissions: list[str]


class StaffQueueItem(BaseModel):
    ticket_id: int
    ticket_number: str
    title: str | None
    current_status: str
    priority: str | None
    created_at: datetime


class StaffDashboard(BaseModel):
    first_name: str | None
    last_name: str | None
    preferred_language: Literal["en", "te"] | None
    designation: str
    department_names: list[str]
    roles: list[str]
    permissions: list[str]
    availability_status: Literal["AVAILABLE", "UNAVAILABLE", "UNKNOWN"] | None
    work_queue: list[StaffQueueItem]


class StaffAvailabilityRequest(BaseModel):
    status: Literal["AVAILABLE", "UNAVAILABLE"]


class StaffPlanAction(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    description: str = Field(min_length=1, max_length=500)
    evidence_to_collect: list[str] = Field(default_factory=list, max_length=5)


class StaffPlanReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    decision: Literal["APPROVE", "REJECT", "MODIFY"]
    note: str | None = Field(default=None, max_length=2000)
    actions: list[StaffPlanAction] | None = Field(default=None, min_length=1, max_length=8)


class StaffCommentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    comment_text: str = Field(min_length=1, max_length=2000)
    visibility: Literal["PUBLIC", "INTERNAL"] = "PUBLIC"


class LanguageUpdate(BaseModel):
    language: Literal["en", "te"]


def check_identity_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    permitted = {
        value.strip() for value in settings.cors_allowed_origins.split(",") if value.strip()
    }
    if origin and origin not in permitted:
        raise HTTPException(status_code=403, detail="Request origin is not permitted")


@app.post(
    "/api/v1/identity/registration/challenges", response_model=ChallengeResponse, tags=["identity"]
)
async def registration_challenge(
    profile: RegistrationRequest, request: Request, response: Response
):
    check_identity_origin(request)
    response.headers["Cache-Control"] = "no-store"
    try:
        service = RegistrationService(
            request.app.state.db_pool, request.app.state.msg91, request.app.state.config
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


@app.post(
    "/api/v1/identity/registration/verify", response_model=RegistrationResponse, tags=["identity"]
)
async def registration_verify(
    payload: RegistrationVerifyRequest, request: Request, response: Response
):
    check_identity_origin(request)
    response.headers["Cache-Control"] = "no-store"
    try:
        service = RegistrationService(
            request.app.state.db_pool, request.app.state.msg91, request.app.state.config
        )
        await service.complete_registration(payload.challenge_id, payload.profile, payload.otp)
        return {"status": "registered", "next_step": "sign_in"}
    except InvalidLogin:
        raise HTTPException(status_code=400, detail="Unable to complete the request") from None
    except Exception:
        raise HTTPException(status_code=503, detail="Unable to complete the request") from None


@app.post(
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
            request.app.state.db_pool, request.app.state.msg91, request.app.state.config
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


@app.post("/api/v1/identity/login/verify", response_model=LoginResponse, tags=["identity"])
async def login_verify(payload: LoginVerifyRequest, request: Request, response: Response):
    check_identity_origin(request)
    try:
        service = LoginService(
            request.app.state.db_pool, request.app.state.msg91, request.app.state.config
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


@app.get("/api/v1/identity/me", tags=["identity"])
async def identity_profile(request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    try:
        async with request.app.state.db_pool.connection() as connection:
            principal = await current_citizen(connection, request)
            row = await citizen_profile(connection, principal["user_id"])
            if row:
                service = LoginService(
                    request.app.state.db_pool, request.app.state.msg91, request.app.state.config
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


@app.get("/api/v1/identity/access", response_model=ApplicationAccess, tags=["identity"])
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


@app.post("/api/v1/identity/language", tags=["identity"])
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


@app.get("/api/v1/staff/dashboard", response_model=StaffDashboard, tags=["staff"])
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


@app.get("/api/v1/staff/cases/{ticket_id}", tags=["staff"])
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


@app.post("/api/v1/identity/me", tags=["identity"])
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


@app.post("/api/v1/identity/email/challenges", response_model=ChallengeResponse, tags=["identity"])
async def email_challenge(request: Request, response: Response):
    check_identity_origin(request)
    response.headers["Cache-Control"] = "no-store"
    try:
        session = request_session_digest(request)
        async with request.app.state.db_pool.connection() as connection:
            principal = await current_citizen(connection, request)
        service = LoginService(
            request.app.state.db_pool, request.app.state.msg91, request.app.state.config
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


@app.post("/api/v1/identity/email/verify", tags=["identity"])
async def email_verify(payload: EmailVerifyRequest, request: Request, response: Response):
    check_identity_origin(request)
    response.headers["Cache-Control"] = "no-store"
    try:
        session = request_session_digest(request)
        async with request.app.state.db_pool.connection() as connection:
            principal = await current_citizen(connection, request)
        service = LoginService(
            request.app.state.db_pool, request.app.state.msg91, request.app.state.config
        )
        await service.verify_email(principal["user_id"], session, payload.challenge_id, payload.otp)
        return {"status": "verified"}
    except (ValueError, InvalidLogin):
        raise HTTPException(status_code=400, detail="Unable to complete the request") from None
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=503, detail="Unable to complete the request") from None


@app.post("/api/v1/identity/logout", tags=["identity"])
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


@app.post("/api/v1/grievances", response_model=GrievanceSubmissionResponse, tags=["grievances"])
async def submit_grievance(payload: GrievanceSubmitRequest, request: Request, response: Response):
    check_identity_origin(request)
    response.headers["Cache-Control"] = "no-store"
    if any(
        (
            payload.title,
            payload.incident_area_id,
            payload.location_source,
            payload.ai_draft_id,
            payload.confirmed_summary,
        )
    ):
        raise HTTPException(status_code=422, detail="Unsupported submission fields")
    normalized = payload.model_dump(mode="json")
    digest = hashlib.sha256(
        json.dumps(normalized, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode(
            "utf-8"
        )
    ).digest()
    audio = None
    evidence = None
    database_write_finished = False
    try:
        if payload.input_mode == "VOICE" or payload.attachment is not None:
            # Authorize both before expensive media validation and before the write.
            async with request.app.state.db_pool.connection() as connection:
                await current_citizen(connection, request)
            async with request.app.state.audio_validation:
                if payload.input_mode == "VOICE":
                    audio = await asyncio.to_thread(
                        save_audio,
                        request.app.state.file_storage,
                        payload.audio_base64,
                        payload.audio_format,
                    )
                if payload.attachment is not None:
                    evidence = await asyncio.to_thread(
                        save_evidence,
                        request.app.state.file_storage,
                        payload.attachment.content_base64,
                        payload.attachment.content_type,
                    )
        async with request.app.state.db_pool.connection() as connection:
            async with connection.transaction():
                principal = await current_citizen(connection, request)
                row = await register_submission(
                    connection,
                    user_id=principal["user_id"],
                    idempotency_key=payload.idempotency_key,
                    request_digest=digest,
                    description=payload.description,
                    language=payload.language,
                    source_channel=payload.source_channel,
                    input_mode=payload.input_mode,
                    audio=audio,
                    evidence=evidence,
                )
                database_write_finished = True
        if not row.created:
            await discard_new_files(request, audio, evidence)
        return {
            "ticket_id": row.ticket_id,
            "ticket_number": row.ticket_number,
            "created": row.created,
            "status": row.status,
            "routing_state": row.routing_state,
            "attachment_stored": evidence is not None,
        }
    except InvalidRecording:
        await discard_new_files(request, audio, evidence)
        raise HTTPException(status_code=422, detail="Invalid recording or attachment") from None
    except (AudioValidationUnavailable, StorageError):
        await discard_new_files(request, audio, evidence)
        raise HTTPException(
            status_code=503, detail="File validation or storage is unavailable"
        ) from None
    except IdempotencyConflict:
        await discard_new_files(request, audio, evidence)
        raise HTTPException(
            status_code=409, detail="Submission key conflicts with another request"
        ) from None
    except HTTPException:
        await discard_new_files(request, audio, evidence)
        raise
    except Exception:
        # Before transaction-body completion no COMMIT has been attempted.
        # A failure during COMMIT is ambiguous, so retain files for reconciliation.
        if not database_write_finished:
            await discard_new_files(request, audio, evidence)
        logger.warning("grievance operation=submit category=database_unavailable")
        raise HTTPException(status_code=503, detail="Unable to submit grievance") from None


async def discard_new_files(request: Request, *files):
    for stored in files:
        if stored is not None:
            try:
                await asyncio.to_thread(request.app.state.file_storage.discard_unreferenced, stored)
            except StorageError:
                logger.warning(
                    "grievance operation=unused_file_cleanup category=storage_unavailable"
                )


def request_session_digest(request: Request) -> bytes:
    token = request.cookies.get("grp_session", "")
    key = base64.b64decode(
        request.app.state.config.identity_session_hmac_key.get_secret_value(),
        altchars=b"-_",
        validate=True,
    )
    return session_digest(token, key)


async def current_citizen(connection, request: Request) -> dict:
    try:
        digest = request_session_digest(request)
    except (ValueError, UnicodeError):
        raise HTTPException(status_code=401, detail="Authentication required") from None
    principal = await session_principal(connection, digest)
    if (
        not principal
        or principal["type_code"] != "CITIZEN"
        or principal["authentication_method"] != "OTP"
    ):
        raise HTTPException(status_code=401, detail="Authentication required")
    return principal


async def current_employee(connection, request: Request) -> dict:
    try:
        digest = request_session_digest(request)
    except (ValueError, UnicodeError):
        raise HTTPException(status_code=401, detail="Authentication required") from None
    principal = await session_principal(connection, digest)
    if (
        not principal
        or principal["type_code"] != "GOVT_EMP"
        or principal["employment_status"] != "ACTIVE"
        or not principal["role_active"]
        or not principal["department_active"]
    ):
        raise HTTPException(status_code=401, detail="Authentication required")
    if principal["authentication_method"] == "DEV_EMPLOYEE":
        if not await reauthorize_development_session(request, connection, principal["user_id"]):
            raise HTTPException(status_code=401, detail="Authentication required")
    elif principal["authentication_method"] != "OTP":
        raise HTTPException(status_code=401, detail="Authentication required")
    return principal


async def current_identity(connection, request: Request) -> dict:
    try:
        principal = await session_principal(connection, request_session_digest(request))
    except (ValueError, UnicodeError):
        raise HTTPException(status_code=401, detail="Authentication required") from None
    if not principal:
        raise HTTPException(status_code=401, detail="Authentication required")
    if principal["type_code"] == "CITIZEN":
        return await current_citizen(connection, request)
    if principal["type_code"] == "GOVT_EMP":
        return await current_employee(connection, request)
    if (
        principal["type_code"] == "SYSTEM_USER"
        and principal["role_code"] == "SYSTEM_ADMIN"
        and principal["role_active"]
        and principal["authentication_method"] == "OTP"
    ):
        return principal
    raise HTTPException(status_code=401, detail="Authentication required")


@app.get("/api/v1/grievances", response_model=list[GrievanceRecord], tags=["grievances"])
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


@app.get("/api/v1/grievances/{ticket_id}", response_model=GrievanceRecord, tags=["grievances"])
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


@app.get("/api/v1/geography/search", response_model=list[LocationSearchResult], tags=["geography"])
async def search_incident_locations(
    request: Request,
    response: Response,
    query: str = Query(min_length=2, max_length=160),
    language: Literal["en", "te"] = "en",
):
    response.headers["Cache-Control"] = "no-store"
    try:
        async with request.app.state.db_pool.connection() as connection:
            await current_citizen(connection, request)
            country_id = await unique_service_country(connection)
            if country_id is None:
                raise HTTPException(status_code=503, detail="Incident locations are unavailable")
            rows = await search_locations(connection, query)
            results = []
            for row in rows:
                hierarchy = await ancestors(connection, row["org_unit_id"])
                if not hierarchy or hierarchy[-1]["parent_org_unit_id"] is not None:
                    continue
                results.append(
                    {
                        "area_id": row["org_unit_id"],
                        "country_id": country_id,
                        "parent_area_id": row["parent_org_unit_id"],
                        "area_kind": row["org_type"],
                        "label": row["org_name"],
                        "official_code": row["org_code"],
                        "parent_path": ", ".join(
                            item["org_name"] for item in reversed(hierarchy[1:])
                        ),
                    }
                )
            return results
    except HTTPException:
        raise
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid geographic query") from None
    except Exception:
        correlation = uuid.uuid4()
        logger.warning(
            "grievance correlation_id=%s operation=location_search category=reference_lookup_error",
            correlation,
        )
        raise HTTPException(status_code=503, detail="Incident locations are unavailable") from None


@app.post(
    "/api/v1/grievances/{ticket_id}/attachments",
    response_model=AttachmentStoredResponse,
    tags=["grievances"],
)
async def add_grievance_attachment(
    ticket_id: int, payload: AttachmentRequest, request: Request, response: Response
):
    check_identity_origin(request)
    response.headers["Cache-Control"] = "no-store"
    stored = None
    database_write_finished = False
    try:
        async with request.app.state.db_pool.connection() as connection:
            principal = await current_citizen(connection, request)
            if not await owns_ticket(connection, principal["user_id"], ticket_id):
                raise HTTPException(status_code=404, detail="Grievance attachment is unavailable")
        async with request.app.state.audio_validation:
            stored = await asyncio.to_thread(
                save_evidence,
                request.app.state.file_storage,
                payload.content_base64,
                payload.content_type,
            )
        async with request.app.state.db_pool.connection() as connection:
            async with connection.transaction():
                principal = await current_citizen(connection, request)
                if not await owns_ticket(connection, principal["user_id"], ticket_id, lock=True):
                    raise HTTPException(
                        status_code=404, detail="Grievance attachment is unavailable"
                    )
                attachment_id = await add_evidence(
                    connection, principal["user_id"], ticket_id, stored
                )
                database_write_finished = True
        return {"status": "stored", "attachment_id": attachment_id}
    except HTTPException:
        await discard_new_files(request, stored)
        raise
    except InvalidRecording:
        raise HTTPException(status_code=422, detail="Invalid grievance attachment") from None
    except (AudioValidationUnavailable, StorageError):
        raise HTTPException(
            status_code=503, detail="File validation or storage is unavailable"
        ) from None
    except Exception:
        if not database_write_finished:
            await discard_new_files(request, stored)
        raise HTTPException(status_code=503, detail="Unable to save this attachment") from None


@app.get(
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
    try:
        digest = request_session_digest(request)
        async with request.app.state.db_pool.connection() as connection:
            principal = await session_principal(connection, digest)
            if not principal or principal["type_code"] not in {"CITIZEN", "GOVT_EMP"}:
                raise HTTPException(status_code=401, detail="Authentication required")
            if principal["type_code"] == "GOVT_EMP":
                principal = await current_employee(connection, request)
            elif principal["authentication_method"] != "OTP":
                raise HTTPException(status_code=401, detail="Authentication required")
            item = await authorized_attachment(
                connection, principal["user_id"], principal["type_code"], ticket_id, attachment_id
            )
        if not item:
            raise HTTPException(status_code=404, detail="Attachment not found")
        if item["file_type"] not in {
            "audio/webm",
            "audio/mp4",
            "audio/wav",
            "audio/mpeg",
            "image/jpeg",
            "image/png",
            "application/pdf",
        }:
            raise StorageError("Invalid stored file type")
        content = await asyncio.to_thread(request.app.state.file_storage.read, item["file_url"])
        return Response(
            content=content,
            media_type=item["file_type"],
            headers={
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Content-Disposition": f'attachment; filename="{item["file_url"].split("/")[-1]}"',
            },
        )
    except (ValueError, UnicodeError):
        raise HTTPException(status_code=401, detail="Authentication required") from None
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=503, detail="Attachment is unavailable") from None


@app.get("/api/v1/geography/countries", response_model=list[CountryOption], tags=["geography"])
async def list_countries(request: Request):
    try:
        async with request.app.state.db_pool.connection() as connection:
            rows = await service_countries(connection)
            return [CountryOption.model_validate(row) for row in rows]
    except Exception:
        raise HTTPException(
            status_code=503, detail="Geographic reference data is unavailable"
        ) from None


@app.get("/api/v1/geography/areas", response_model=list[AreaOption], tags=["geography"])
async def list_areas(
    request: Request,
    country_id: int = Query(gt=0),
    parent_id: int | None = Query(default=None, gt=0),
    language: Literal["en", "te"] = "en",
):
    try:
        async with request.app.state.db_pool.connection() as connection:
            return await child_areas(connection, country_id, parent_id)
    except Exception:
        raise HTTPException(
            status_code=503, detail="Geographic reference data is unavailable"
        ) from None


@app.get("/health/live", tags=["health"])
def live():
    return {"status": "alive"}


@app.get("/health/ready", tags=["health"])
async def ready(request: Request):
    try:
        await check_schema(request.app.state.db_pool)
    except Exception:
        raise HTTPException(
            status_code=503, detail="Database or schema readiness unavailable"
        ) from None
    return {"status": "ready", "database": "ready"}


@app.get("/health/workers", tags=["health"])
def grievance_worker_health(request: Request):
    if not request.app.state.worker.healthy:
        raise HTTPException(status_code=503, detail="Integrated worker is unavailable")
    return {"status": "ready"}
