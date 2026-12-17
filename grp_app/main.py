from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from typing import Any, Literal
import hashlib
import json
import logging
import re
from datetime import datetime
from pathlib import Path
import traceback

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import text

from grp_app.database import make_engine, schema_ready
from grp_app.settings import settings
from grp_app.workflow import WORKFLOW, WorkflowResult, run_workflow
from grp_app.citizen_identity import CitizenIdentity, IdentityFailure
from grp_app.identity_contracts import ProfileUpdate, RegistrationRequest, normalize_email, normalize_mobile
from grp_app.providers import MSG91Client
from grp_app.providers import OpenRouterClient, ProviderError
from grp_app.intake_ai import (IntakeUnderstanding, build_speech_graph,
                               build_understanding_graph, build_voice_intake_graph)
from grp_app.agents.workflow import run_case_processing_agents
from grp_app.agents.contracts import GeographyAgentOutput, IntakeAgentOutput
from grp_app.ai.prompts.intake import PROMPT_VERSION as INTAKE_PROMPT_VERSION
import base64
import ipaddress
import uuid

engine = make_engine()
logger = logging.getLogger('uvicorn.error')
SMOKE_ATTEMPT_MARKER = Path(__file__).resolve().parents[1] / '.tmp' / 'openrouter-synthetic-smoke.once'


def safe_database_diagnostics(exc: Exception) -> tuple[str, str, str, str]:
    original = getattr(exc, 'orig', None)
    diag = getattr(original, 'diag', None)
    sqlstate = getattr(original, 'sqlstate', None)
    primary = getattr(diag, 'message_primary', None)

    diagnostic_column = getattr(diag, 'column_name', None)
    if not diagnostic_column and isinstance(primary, str):
        match = re.fullmatch(r'column "([A-Za-z_][A-Za-z0-9_]*)" does not exist', primary)
        if match:
            diagnostic_column = match.group(1)

    def identifier(value: object) -> str:
        if isinstance(value, str) and len(value) <= 63 and re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', value):
            return value
        return 'unavailable'

    return (
        sqlstate if isinstance(sqlstate, str) and re.fullmatch(r'[0-9A-Z]{5}', sqlstate) else 'unavailable',
        identifier(diagnostic_column),
        identifier(getattr(diag, 'table_name', None)),
        identifier(getattr(diag, 'constraint_name', None)),
    )


@asynccontextmanager
async def lifespan(_: FastAPI):
    yield
    engine.dispose()


app = FastAPI(title="GRP Application API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in settings.cors_allowed_origins.split(",") if origin.strip()],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
    allow_credentials=True,
)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    # FastAPI's default validation response can echo the submitted OTP and profile.
    if request.url.path.startswith('/api/v1/identity/'):
        if request.url.path == '/api/v1/identity/registration/challenges':
            allowed = {'first_name', 'last_name', 'mobile', 'email', 'country_id', 'state_area_id',
                       'district_area_id', 'sub_district_area_id', 'local_body_area_id', 'city_area_id',
                       'address_line1', 'address_line2', 'postal_code', 'language'}
            fields = sorted({err['loc'][1] for err in exc.errors()
                             if len(err.get('loc', ())) == 2 and err['loc'][0] == 'body'
                             and err['loc'][1] in allowed})
            return JSONResponse(status_code=422, content={'detail': 'Invalid request', 'fields': fields},
                                headers={'Cache-Control': 'no-store'})
        if request.url.path.endswith('/verify') and settings.identity_enabled:
            try:
                await run_in_threadpool(identity_service()._failure, uuid.uuid4(), 'INVALID')
            except (IdentityFailure, HTTPException):
                return JSONResponse(status_code=503, content={'detail': 'Unable to complete the request'},
                                    headers={'Cache-Control': 'no-store'})
        return JSONResponse(status_code=422, content={'detail': 'Invalid request'},
                            headers={'Cache-Control': 'no-store'})
    if request.url.path.startswith('/api/v1/grievances') or request.url.path.startswith('/api/v1/ai/'):
        return JSONResponse(status_code=422, content={'detail': 'Invalid request'},
                            headers={'Cache-Control': 'no-store'})
    if request.url.path.startswith('/api/v1/admin/'):
        return JSONResponse(status_code=422, content={'detail': 'Invalid request'},
                            headers={'Cache-Control': 'no-store'})
    if request.url.path.startswith('/api/v1/staff/'):
        return JSONResponse(status_code=422, content={'detail': 'Invalid request'},
                            headers={'Cache-Control': 'no-store'})
    return await request_validation_exception_handler(request, exc)


class IntakePreview(BaseModel):
    text: str = Field(min_length=3, max_length=5000)
    language: Literal["en", "te"]


class RuntimeStatus(BaseModel):
    api: Literal["ready"]
    database: Literal["ready", "unavailable"]
    liquibase: Literal["tracking", "unavailable"]
    workflow: Literal["ready", "unavailable"]
    provider: Literal["deterministic-mock", "openrouter"]
    content_ai: Literal["ready", "synthetic_only", "approval_pending", "unavailable"]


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
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    mobile: str
    official_email: str
    employee_number: str = Field(min_length=1, max_length=100)
    designation_role_id: int = Field(gt=0)
    department_id: int = Field(gt=0)
    application_role: Literal['OFFICER','SUPERVISOR']
    jurisdiction_area_ids: list[int] = Field(min_length=1, max_length=20)

    @field_validator('mobile')
    @classmethod
    def mobile_format(cls, value: str) -> str:
        return normalize_mobile(value)

    @field_validator('official_email')
    @classmethod
    def email_format(cls, value: str) -> str:
        return normalize_email(value)

    @field_validator('jurisdiction_area_ids')
    @classmethod
    def unique_jurisdictions(cls, value: list[int]) -> list[int]:
        if any(area_id < 1 for area_id in value) or len(value) != len(set(value)):
            raise ValueError('Invalid jurisdiction')
        return value


class AdminStaffOption(BaseModel):
    option_type: Literal['DEPARTMENT','DESIGNATION']
    option_id: int
    label: str


class AdminStaffOptions(BaseModel):
    departments: list[AdminStaffOption]
    designations: list[AdminStaffOption]


class GrievanceAttachmentUpload(BaseModel):
    model_config = ConfigDict(extra='forbid')
    file_name: str = Field(min_length=1, max_length=255)
    content_type: Literal['image/jpeg','image/png','application/pdf']
    content_base64: str = Field(min_length=8, max_length=13_400_000, repr=False)


class GrievanceSubmitRequest(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    idempotency_key: uuid.UUID
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, min_length=1, max_length=10000)
    audio_base64: str | None = Field(default=None, min_length=8, max_length=13_400_000, repr=False)
    audio_format: Literal['webm','m4a','mp4','wav','mp3'] | None = None
    language: Literal['en', 'te']
    incident_area_id: int | None = Field(default=None, gt=0)
    location_source: Literal['CITIZEN_TEXT_CONFIRMATION','CITIZEN_SELECTED','UNRESOLVED'] | None = None
    input_mode: Literal['TEXT','VOICE'] = 'TEXT'
    ai_draft_id: uuid.UUID | None = None
    confirmed_summary: str | None = Field(default=None, max_length=2000)
    external_ai_consent: bool = False
    source_channel: Literal['WEB', 'MOBILE']
    attachment: GrievanceAttachmentUpload | None = None

    @model_validator(mode='after')
    def require_one_input(self):
        if self.input_mode == 'TEXT' and (not self.description or self.audio_base64 is not None or self.audio_format is not None):
            raise ValueError('Text input must contain only a description')
        if self.input_mode == 'VOICE' and (self.description is not None or self.audio_base64 is None or self.audio_format is None):
            raise ValueError('Voice input must contain a recording')
        return self


class GrievanceRecord(BaseModel):
    ticket_id: int
    ticket_number: str
    title: str
    current_status: str
    created_at: datetime
    description: str
    language_code: str
    priority: str | None = None
    incident_area_id: int | None
    area_label: str
    summary: str | None = None
    department_name: str | None = None
    officer_name: str | None = None
    officer_designation: str | None = None
    officer_public_email: str | None = None
    routing_state: str | None = None
    routing_reason: str | None = None
    status_history: list[dict[str, object]] = Field(default_factory=list)


class ClarificationExchange(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    question: str = Field(min_length=1, max_length=500)
    answer: str = Field(min_length=1, max_length=1000)


class AIIntakeRequest(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=10000)
    language: Literal['en', 'te']
    external_ai_consent: bool = False
    clarification_history: list[ClarificationExchange] = Field(default_factory=list, max_length=5)


class AIVoiceIntakeRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    audio_base64: str = Field(min_length=8, max_length=13_400_000, repr=False)
    audio_format: Literal['webm','m4a','mp4','wav','mp3']
    language: Literal['en','te']
    external_ai_consent: bool = False


class AISpeechRequest(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=1000)
    language: Literal['en','te']
    external_ai_consent: bool = False


class LocationSearchResult(BaseModel):
    area_id: int
    country_id: int
    parent_area_id: int | None
    area_kind: str
    label: str
    parent_path: str
    official_code: str | None


class AIIntakeResponse(IntakeUnderstanding):
    draft_id: uuid.UUID
    transcript: str = Field(max_length=10000)
    location_matches: list[LocationSearchResult] = Field(default_factory=list, max_length=50)


class LocationConfirmationRequest(BaseModel):
    area_id: int = Field(gt=0)


class CitizenMessage(BaseModel):
    ticket_id: int
    ticket_number: str
    comment_text: str
    created_at: datetime


class AttachmentRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    file_name: str = Field(min_length=1, max_length=255)
    content_type: Literal['image/jpeg','image/png','application/pdf']
    content_base64: str = Field(min_length=8, max_length=13_400_000, repr=False)


def _decode_attachment(payload: GrievanceAttachmentUpload | AttachmentRequest) -> tuple[bytes, bytes]:
    try:
        content = base64.b64decode(payload.content_base64, validate=True)
    except (ValueError, base64.binascii.Error):
        raise HTTPException(status_code=422, detail='Invalid attachment') from None
    if not content or len(content) > 10_000_000:
        raise HTTPException(status_code=413, detail='Attachment is too large')
    valid_signature = {
        'application/pdf': content.startswith(b'%PDF-'),
        'image/png': content.startswith(b'\x89PNG\r\n\x1a\n'),
        'image/jpeg': content.startswith(b'\xff\xd8\xff'),
    }[payload.content_type]
    if not valid_signature:
        raise HTTPException(status_code=422, detail='Attachment type does not match its content')
    return content, hashlib.sha256(content).digest()


def _decode_voice_input(payload: GrievanceSubmitRequest) -> tuple[bytes, str] | None:
    if payload.audio_base64 is None:
        return None
    try:
        content = base64.b64decode(payload.audio_base64, validate=True)
    except (ValueError, base64.binascii.Error):
        raise HTTPException(status_code=422, detail='Invalid recording') from None
    if not content or len(content) > 10_000_000:
        raise HTTPException(status_code=413, detail='Recording is too large')
    content_type = {'webm': 'audio/webm', 'm4a': 'audio/mp4', 'mp4': 'audio/mp4',
                    'wav': 'audio/wav', 'mp3': 'audio/mpeg'}[payload.audio_format]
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
    first_name: str
    last_name: str
    preferred_language: Literal['en','te']
    designation: str
    department_names: list[str]
    roles: list[str]
    permissions: list[str]
    availability_status: Literal['AVAILABLE','UNAVAILABLE','UNKNOWN'] | None
    work_queue: list[StaffQueueItem]


class StaffAvailabilityRequest(BaseModel):
    status: Literal['AVAILABLE','UNAVAILABLE']


class StaffPlanAction(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    description: str = Field(min_length=1, max_length=500)
    evidence_to_collect: list[str] = Field(default_factory=list, max_length=5)


class StaffPlanReviewRequest(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    decision: Literal['APPROVE','REJECT','MODIFY']
    note: str | None = Field(default=None, max_length=2000)
    actions: list[StaffPlanAction] | None = Field(default=None, min_length=1, max_length=8)


class StaffCommentRequest(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    comment_text: str = Field(min_length=1, max_length=2000)
    visibility: Literal['PUBLIC','INTERNAL'] = 'PUBLIC'


class LanguageUpdate(BaseModel):
    language: Literal['en','te']


def read_application_access(actor: int) -> dict[str, list[str]]:
    with engine.begin() as connection:
        connection.execute(text("SELECT set_config('grp.actor_user_id',:actor,true)"), {'actor': str(actor)})
        rows = connection.execute(text('SELECT role_code,permission_code FROM grp_api.current_application_access()')).all()
    return {'roles': sorted({row.role_code for row in rows}),
            'permissions': sorted({row.permission_code for row in rows})}


def identity_service() -> CitizenIdentity:
    if not settings.identity_enabled or not settings.msg91_enabled:
        raise HTTPException(status_code=503, detail='Identity service is unavailable')
    provider = MSG91Client(settings.msg91_auth_key.get_secret_value(), settings.msg91_widget_id, settings.provider_timeout_seconds)
    decode = lambda value: base64.b64decode(value.get_secret_value(), altchars=b'-_', validate=True)
    return CitizenIdentity(engine, provider, decode(settings.identity_challenge_encryption_key),
                           decode(settings.identity_binding_hmac_key), decode(settings.identity_session_hmac_key))


def check_identity_origin(request: Request) -> None:
    origin = request.headers.get('origin')
    permitted = {value.strip() for value in settings.cors_allowed_origins.split(',') if value.strip()}
    if origin and origin not in permitted:
        raise HTTPException(status_code=403, detail='Request origin is not permitted')


def identity_error(exc: IdentityFailure):
    code = {'rate_limit': 429, 'invalid': 400, 'unauthorized': 401, 'unavailable': 503}.get(exc.code, 503)
    headers = {'Cache-Control': 'no-store'}
    if exc.correlation_id is not None:
        headers['X-Correlation-ID'] = str(exc.correlation_id)
    raise HTTPException(status_code=code, detail='Unable to complete the request', headers=headers) from None


def authenticated_principal(request: Request) -> dict[str, Any]:
    try:
        return identity_service().principal(request.cookies.get('grp_session', ''))
    except IdentityFailure as exc:
        identity_error(exc)


def authenticated_staff_principal(request: Request) -> dict[str, Any]:
    principal = authenticated_principal(request)
    try:
        roles = set(read_application_access(principal['user_id'])['roles'])
    except Exception:
        correlation = uuid.uuid4()
        logger.warning('identity correlation_id=%s operation=workspace_authorization category=database_unavailable', correlation)
        raise HTTPException(status_code=503, detail='Unable to complete the request') from None
    if not (principal['user_type'] == '2' and roles.intersection({'OFFICER','SUPERVISOR','ADMINISTRATOR'}) or
            principal['user_type'] == '3' and 'ADMINISTRATOR' in roles):
        raise HTTPException(status_code=403, detail='Access is not permitted')
    return principal


def authenticated_citizen_principal(request: Request) -> dict[str, Any]:
    principal = authenticated_principal(request)
    if principal['user_type'] != '1':
        raise HTTPException(status_code=403, detail='Access is not permitted')
    try:
        if 'CITIZEN' not in read_application_access(principal['user_id'])['roles']:
            raise HTTPException(status_code=403, detail='Access is not permitted')
    except HTTPException:
        raise
    except Exception:
        correlation = uuid.uuid4()
        logger.warning('identity correlation_id=%s operation=citizen_authorization category=database_unavailable', correlation)
        raise HTTPException(status_code=503, detail='Unable to complete the request') from None
    return principal


@app.post('/api/v1/identity/registration/challenges', tags=['identity'])
def registration_challenge(profile: RegistrationRequest, request: Request):
    check_identity_origin(request)
    try:
        challenge = identity_service().begin('REGISTER', profile.mobile, request.client.host if request.client else 'unknown', profile)
        return {'challenge_id': str(challenge)}
    except IdentityFailure as exc:
        identity_error(exc)


@app.post('/api/v1/identity/registration/verify', tags=['identity'])
def registration_verify(payload: RegistrationVerifyRequest, request: Request):
    check_identity_origin(request)
    try:
        identity_service().register(payload.challenge_id, payload.profile, payload.otp)
        return {'status': 'registered', 'next_step': 'sign_in'}
    except IdentityFailure as exc:
        identity_error(exc)


@app.post('/api/v1/identity/login/challenges', tags=['identity'])
def login_challenge(payload: LoginChallengeRequest, request: Request):
    check_identity_origin(request)
    try:
        challenge = identity_service().begin('LOGIN', payload.contact, request.client.host if request.client else 'unknown')
        return {'challenge_id': str(challenge)}
    except IdentityFailure as exc:
        identity_error(exc)


@app.post('/api/v1/identity/login/verify', tags=['identity'])
def login_verify(payload: LoginVerifyRequest, request: Request, response: Response):
    check_identity_origin(request)
    service = identity_service()
    try:
        token = service.login(payload.challenge_id, payload.contact, payload.otp)
        principal = service.principal(token)
        roles = set(read_application_access(principal['user_id'])['roles'])
        landing = next((route for role, route in (('ADMINISTRATOR','administrator'),
            ('SUPERVISOR','supervisor'),('OFFICER','officer'),('CITIZEN','citizen')) if role in roles), '')
        if not landing:
            service.logout(token)
            raise IdentityFailure('unauthorized')
        response.set_cookie('grp_session', token, max_age=8 * 3600, httponly=True,
                            secure=settings.app_env != 'development', samesite='strict', path='/')
        response.headers['Cache-Control'] = 'no-store'
        return {'status': 'authenticated', 'landing': landing}
    except IdentityFailure as exc:
        identity_error(exc)


@app.get('/api/v1/identity/me', tags=['identity'])
def identity_profile(request: Request, response: Response):
    response.headers['Cache-Control'] = 'no-store'
    try:
        return identity_service().profile(request.cookies.get('grp_session', ''))
    except IdentityFailure as exc:
        identity_error(exc)


@app.get('/api/v1/identity/access', response_model=ApplicationAccess, tags=['identity'])
def identity_access(request: Request, response: Response):
    response.headers['Cache-Control'] = 'no-store'
    try:
        actor = identity_service().principal(request.cookies.get('grp_session', ''))['user_id']
    except IdentityFailure as exc:
        identity_error(exc)
    correlation = uuid.uuid4()
    try:
        return ApplicationAccess(**read_application_access(actor))
    except Exception:
        logger.warning('identity correlation_id=%s operation=application_access category=authorization_unavailable', correlation)
        raise HTTPException(status_code=503, detail='Unable to complete the request') from None


@app.post('/api/v1/identity/language', tags=['identity'])
def identity_update_language(payload: LanguageUpdate, request: Request, response: Response):
    check_identity_origin(request)
    response.headers['Cache-Control'] = 'no-store'
    principal = authenticated_principal(request)
    correlation = uuid.uuid4()
    try:
        with engine.begin() as connection:
            connection.execute(text("SELECT set_config('grp.actor_user_id',:actor,true)"),
                               {'actor': str(principal['user_id'])})
            connection.execute(text('SELECT grp_api.set_preferred_language(:actor,:language,:correlation)'), {
                'actor': principal['user_id'], 'language': payload.language, 'correlation': correlation})
        return {'status': 'updated', 'preferred_language': payload.language}
    except Exception as exc:
        sqlstate, _, _, _ = safe_database_diagnostics(exc)
        logger.warning('identity correlation_id=%s operation=language_update category=database sqlstate=%s',
                       correlation, sqlstate)
        raise HTTPException(status_code=503, detail='Unable to update language preference') from None


def audit_bootstrap_denial(correlation: uuid.UUID, reason: str = 'UNAUTHORIZED') -> None:
    try:
        with engine.begin() as connection:
            connection.execute(text('SELECT grp_audit.record_auth_failure(:id,:reason)'),
                               {'id': str(correlation), 'reason': reason})
    except Exception:
        logger.warning('identity correlation_id=%s operation=first_admin_bootstrap_audit category=database_unavailable', correlation)
        raise HTTPException(status_code=503, detail='Unable to complete the request') from None


@app.post('/api/v1/admin/bootstrap', tags=['administration'])
def bootstrap_first_administrator(request: Request, response: Response):
    """One-time local development bootstrap for the first fully verified citizen."""
    response.headers['Cache-Control'] = 'no-store'
    if settings.app_env != 'development':
        raise HTTPException(status_code=404, detail='Not found')
    try:
        peer = ipaddress.ip_address(request.client.host if request.client else '')
    except ValueError:
        raise HTTPException(status_code=404, detail='Not found') from None
    if not peer.is_loopback:
        raise HTTPException(status_code=404, detail='Not found')
    correlation = uuid.uuid4()
    origin = request.headers.get('origin')
    permitted = {value.strip() for value in settings.cors_allowed_origins.split(',') if value.strip()}
    if not origin or origin not in permitted:
        audit_bootstrap_denial(correlation, 'OTHER')
        raise HTTPException(status_code=403, detail='Request origin is not permitted')
    service = identity_service()
    try:
        principal = service.principal(request.cookies.get('grp_session', ''))
    except IdentityFailure as exc:
        identity_error(exc)
    if principal['user_type'] != '1':
        audit_bootstrap_denial(correlation)
        raise HTTPException(status_code=403, detail='Access is not permitted')
    try:
        with engine.begin() as connection:
            connection.execute(text("SELECT set_config('grp.correlation_id',:id,true),set_config('grp.actor_user_id',:actor,true)"),
                               {'id': str(correlation), 'actor': str(principal['user_id'])})
            created = connection.execute(text('SELECT grp_api.bootstrap_first_application_admin(:actor)'),
                                         {'actor': principal['user_id']}).scalar_one()
    except Exception:
        logger.warning('identity correlation_id=%s operation=first_admin_bootstrap category=database_unavailable', correlation)
        raise HTTPException(status_code=503, detail='Unable to complete the request') from None
    if not created:
        raise HTTPException(status_code=409, detail='Administrator bootstrap is unavailable')
    response.headers['Cache-Control'] = 'no-store'
    return {'status': 'administrator_ready', 'landing': 'administrator'}


def authorized_application_permission(request: Request, permission_code: str) -> dict:
    correlation = uuid.uuid4()
    try:
        principal = identity_service().principal(request.cookies.get('grp_session', ''))
    except IdentityFailure as exc:
        audit_bootstrap_denial(correlation)
        identity_error(exc)
    try:
        access = read_application_access(principal['user_id'])
    except Exception:
        logger.warning('identity correlation_id=%s operation=application_access category=authorization_unavailable', correlation)
        raise HTTPException(status_code=503, detail='Unable to complete the request') from None
    if permission_code not in access['permissions']:
        audit_bootstrap_denial(correlation)
        raise HTTPException(status_code=403, detail='Access is not permitted')
    return principal


def authorized_staff_provisioner(request: Request) -> dict:
    return authorized_application_permission(request, 'STAFF_PROVISION')


@app.post('/api/v1/admin/citizens', tags=['administration'])
def admin_provision_citizen(payload: RegistrationRequest, request: Request, response: Response):
    check_identity_origin(request)
    response.headers['Cache-Control'] = 'no-store'
    principal = authorized_application_permission(request, 'CITIZEN_PROVISION')
    correlation = uuid.uuid4()
    try:
        with engine.begin() as connection:
            connection.execute(text("SELECT set_config('grp.correlation_id',:id,true),set_config('grp.actor_user_id',:actor,true)"),
                               {'id':str(correlation),'actor':str(principal['user_id'])})
            user_id = connection.execute(text('''SELECT grp_api.admin_provision_citizen(
                :first_name,:last_name,:mobile,:email,:country_id,:state_id,:district_id,
                :subdistrict_id,:localbody_id,:city_id,:address1,:address2,:postal,:language)'''), {
                    'first_name':payload.first_name,'last_name':payload.last_name,'mobile':payload.mobile,
                    'email':payload.email,'country_id':payload.country_id,'state_id':payload.state_area_id,
                    'district_id':payload.district_area_id,'subdistrict_id':payload.sub_district_area_id,
                    'localbody_id':payload.local_body_area_id,'city_id':payload.city_area_id,
                    'address1':payload.address_line1,'address2':payload.address_line2,
                    'postal':payload.postal_code,'language':payload.language,
                }).scalar_one()
        return {'status':'pending_verification','user_id':user_id}
    except Exception as exc:
        sqlstate = getattr(getattr(exc,'orig',None),'sqlstate',None)
        logger.warning('identity correlation_id=%s operation=citizen_provision category=database sqlstate=%s',
                       correlation, sqlstate if isinstance(sqlstate,str) and len(sqlstate)==5 else 'unavailable')
        if sqlstate == '23505':
            audit_bootstrap_denial(correlation, 'OTHER')
            raise HTTPException(status_code=409, detail='The citizen account conflicts with an existing record') from None
        if sqlstate == '42501':
            audit_bootstrap_denial(correlation)
            raise HTTPException(status_code=403, detail='Access is not permitted') from None
        if sqlstate == '22023':
            raise HTTPException(status_code=422, detail='Invalid citizen provisioning request') from None
        raise HTTPException(status_code=503, detail='Unable to complete the request') from None


@app.post('/api/v1/identity/provisioned-citizen/challenges', tags=['identity'])
def provisioned_citizen_challenge(payload: LoginChallengeRequest, request: Request, response: Response):
    check_identity_origin(request)
    response.headers['Cache-Control'] = 'no-store'
    try:
        challenge = identity_service().begin_provisioned_citizen_verification(
            payload.contact, request.client.host if request.client else 'unknown')
        return {'challenge_id':str(challenge),'status':'if_eligible_sent'}
    except IdentityFailure as exc:
        identity_error(exc)


@app.post('/api/v1/identity/provisioned-citizen/verify', tags=['identity'])
def provisioned_citizen_verify(payload: LoginVerifyRequest, request: Request, response: Response):
    check_identity_origin(request)
    response.headers['Cache-Control'] = 'no-store'
    try:
        identity_service().verify_provisioned_citizen(payload.challenge_id,payload.contact,payload.otp)
        return {'status':'verified','next_step':'sign_in'}
    except IdentityFailure as exc:
        identity_error(exc)


@app.get('/api/v1/admin/staff/options', response_model=AdminStaffOptions, tags=['administration'])
def admin_staff_options(request: Request, response: Response):
    response.headers['Cache-Control'] = 'no-store'
    principal = authorized_staff_provisioner(request)
    correlation = uuid.uuid4()
    try:
        with engine.begin() as connection:
            connection.execute(text("SELECT set_config('grp.actor_user_id',:actor,true)"), {'actor':str(principal['user_id'])})
            rows = connection.execute(text('SELECT * FROM grp_api.admin_staff_options() ORDER BY option_type,label')).mappings().all()
        return AdminStaffOptions(
            departments=[AdminStaffOption(**row) for row in rows if row['option_type']=='DEPARTMENT'],
            designations=[AdminStaffOption(**row) for row in rows if row['option_type']=='DESIGNATION'])
    except Exception:
        logger.warning('identity correlation_id=%s operation=staff_provision_options category=database_unavailable', correlation)
        raise HTTPException(status_code=503, detail='Unable to complete the request') from None


@app.post('/api/v1/admin/staff', tags=['administration'])
def admin_provision_staff(payload: StaffProvisionRequest, request: Request, response: Response):
    check_identity_origin(request)
    response.headers['Cache-Control'] = 'no-store'
    principal = authorized_staff_provisioner(request)
    correlation = uuid.uuid4()
    try:
        with engine.begin() as connection:
            connection.execute(text("SELECT set_config('grp.correlation_id',:id,true),set_config('grp.actor_user_id',:actor,true)"),
                               {'id':str(correlation),'actor':str(principal['user_id'])})
            user_id = connection.execute(text('''SELECT grp_api.admin_provision_staff(
                :first_name,:last_name,:mobile,:email,:employee_number,:designation_role_id,
                :department_id,:application_role,:jurisdiction_area_ids)'''), {
                    'first_name':payload.first_name,'last_name':payload.last_name,'mobile':payload.mobile,
                    'email':payload.official_email,'employee_number':payload.employee_number,
                    'designation_role_id':payload.designation_role_id,'department_id':payload.department_id,
                    'application_role':payload.application_role,'jurisdiction_area_ids':payload.jurisdiction_area_ids,
                }).scalar_one()
        return {'status':'pending_verification','user_id':user_id}
    except Exception as exc:
        sqlstate = getattr(getattr(exc,'orig',None),'sqlstate',None)
        logger.warning('identity correlation_id=%s operation=staff_provision category=database sqlstate=%s',
                       correlation, sqlstate if isinstance(sqlstate,str) and len(sqlstate)==5 else 'unavailable')
        if sqlstate == '23505':
            audit_bootstrap_denial(correlation, 'OTHER')
            raise HTTPException(status_code=409, detail='The staff account conflicts with an existing record') from None
        if sqlstate == '42501':
            audit_bootstrap_denial(correlation)
            raise HTTPException(status_code=403, detail='Access is not permitted') from None
        if sqlstate == '22023':
            raise HTTPException(status_code=422, detail='Invalid staff provisioning request') from None
        raise HTTPException(status_code=503, detail='Unable to complete the request') from None


@app.post('/api/v1/identity/staff-verification/challenges', tags=['identity'])
def staff_verification_challenge(payload: StaffVerificationRequest, request: Request, response: Response):
    check_identity_origin(request)
    response.headers['Cache-Control'] = 'no-store'
    try:
        challenge = identity_service().begin_staff_verification(payload.contact,
            request.client.host if request.client else 'unknown')
        return {'challenge_id':str(challenge),'status':'if_eligible_sent'}
    except IdentityFailure as exc:
        identity_error(exc)


@app.post('/api/v1/identity/staff-verification/verify', tags=['identity'])
def staff_verification_complete(payload: StaffVerificationCompleteRequest, request: Request, response: Response):
    check_identity_origin(request)
    response.headers['Cache-Control'] = 'no-store'
    try:
        activated = identity_service().verify_staff_contact(payload.challenge_id,payload.contact,payload.otp)
        return {'status':'verified','account_ready':activated,'next_step':'sign_in' if activated else 'verify_other_contact'}
    except IdentityFailure as exc:
        identity_error(exc)


@app.get('/api/v1/staff/dashboard', response_model=StaffDashboard, tags=['staff'])
def staff_dashboard(request: Request, response: Response):
    response.headers['Cache-Control'] = 'no-store'
    principal = authenticated_staff_principal(request)
    correlation = uuid.uuid4()
    try:
        with engine.begin() as connection:
            connection.execute(text("SELECT set_config('grp.actor_user_id',:actor,true)"),
                               {'actor': str(principal['user_id'])})
            rows = connection.execute(text('SELECT role_code,permission_code FROM grp_api.current_application_access()')).all()
            access = {'roles': sorted({row.role_code for row in rows}),
                      'permissions': sorted({row.permission_code for row in rows})}
            dashboard = connection.execute(text('SELECT * FROM grp_api.current_staff_dashboard()')).mappings().first()
            if not dashboard:
                raise HTTPException(status_code=403, detail='Access is not permitted')
            queue = connection.execute(text('SELECT * FROM grp_api.current_staff_work_queue() ORDER BY created_at DESC')).mappings().all()
            availability = None
            if 'OFFICER' in access['roles'] or 'SUPERVISOR' in access['roles']:
                availability = connection.execute(text('SELECT grp_api.current_staff_availability()')).scalar_one()
            return StaffDashboard(**dashboard, preferred_language=principal['preferred_language'], **access,
                                  availability_status=availability,
                                  work_queue=[StaffQueueItem(**item) for item in queue])
    except HTTPException:
        raise
    except Exception:
        logger.warning('identity correlation_id=%s operation=staff_dashboard category=authorization_unavailable', correlation)
        raise HTTPException(status_code=503, detail='Unable to complete the request') from None


@app.get('/api/v1/staff/cases/{ticket_id}', tags=['staff'])
def staff_case_detail(ticket_id: int, request: Request, response: Response):
    response.headers['Cache-Control'] = 'no-store'
    principal = authenticated_staff_principal(request)
    correlation = uuid.uuid4()
    try:
        with engine.begin() as connection:
            connection.execute(text("SELECT set_config('grp.actor_user_id',:actor,true)"),
                               {'actor': str(principal['user_id'])})
            case = connection.execute(text('SELECT grp_api.staff_case_detail(:actor,:ticket)'), {
                'actor': principal['user_id'], 'ticket': ticket_id}).scalar_one_or_none()
        if case is None:
            raise HTTPException(status_code=404, detail='Case is unavailable')
        return case
    except HTTPException:
        raise
    except Exception as exc:
        sqlstate, _, _, _ = safe_database_diagnostics(exc)
        if sqlstate == '42501':
            raise HTTPException(status_code=404, detail='Case is unavailable') from None
        logger.warning('grievance correlation_id=%s operation=staff_case_detail category=database sqlstate=%s',
                       correlation, sqlstate)
        raise HTTPException(status_code=503, detail='Unable to load this case') from None


@app.post('/api/v1/staff/availability', tags=['staff'])
def staff_set_availability(payload: StaffAvailabilityRequest, request: Request, response: Response):
    check_identity_origin(request)
    response.headers['Cache-Control'] = 'no-store'
    principal = authenticated_staff_principal(request)
    correlation = uuid.uuid4()
    try:
        with engine.begin() as connection:
            connection.execute(text("SELECT set_config('grp.actor_user_id',:actor,true)"),
                               {'actor': str(principal['user_id'])})
            connection.execute(text('SELECT grp_api.set_staff_availability(:actor,:status,:correlation)'), {
                'actor': principal['user_id'], 'status': payload.status, 'correlation': correlation})
        return {'availability_status': payload.status}
    except Exception as exc:
        sqlstate, _, _, _ = safe_database_diagnostics(exc)
        logger.warning('grievance correlation_id=%s operation=staff_availability category=database sqlstate=%s',
                       correlation, sqlstate)
        raise HTTPException(status_code=403 if sqlstate == '42501' else 503,
                            detail='Availability could not be updated') from None


@app.post('/api/v1/staff/cases/{ticket_id}/start-work', tags=['staff'])
def staff_start_work(ticket_id: int, request: Request, response: Response):
    check_identity_origin(request)
    response.headers['Cache-Control'] = 'no-store'
    principal = authenticated_staff_principal(request)
    correlation = uuid.uuid4()
    try:
        with engine.begin() as connection:
            connection.execute(text("SELECT set_config('grp.actor_user_id',:actor,true)"),
                               {'actor': str(principal['user_id'])})
            status = connection.execute(text('SELECT grp_api.start_staff_work(:actor,:ticket,:correlation)'), {
                'actor': principal['user_id'], 'ticket': ticket_id, 'correlation': correlation}).scalar_one()
        return {'current_status': status}
    except Exception as exc:
        sqlstate, _, _, _ = safe_database_diagnostics(exc)
        logger.warning('grievance correlation_id=%s operation=staff_start_work category=database sqlstate=%s',
                       correlation, sqlstate)
        code = 403 if sqlstate == '42501' else 409 if sqlstate == '40001' else 503
        raise HTTPException(status_code=code, detail='Work could not be started') from None


@app.post('/api/v1/staff/cases/{ticket_id}/action-plans/{plan_id}/review', tags=['staff'])
def staff_review_action_plan(ticket_id: int, plan_id: int, payload: StaffPlanReviewRequest,
                             request: Request, response: Response):
    check_identity_origin(request)
    response.headers['Cache-Control'] = 'no-store'
    principal = authenticated_staff_principal(request)
    if payload.decision == 'MODIFY' and not payload.actions:
        raise HTTPException(status_code=422, detail='Modified plans need at least one action')
    if payload.decision != 'MODIFY' and payload.actions is not None:
        raise HTTPException(status_code=422, detail='Actions are only accepted for a modified plan')
    correlation = uuid.uuid4()
    try:
        with engine.begin() as connection:
            connection.execute(text("SELECT set_config('grp.actor_user_id',:actor,true)"),
                               {'actor': str(principal['user_id'])})
            result = connection.execute(text('''SELECT grp_api.review_staff_action_plan(
                :actor,:ticket,:plan,:decision,:note,CAST(:actions AS jsonb),:correlation)'''), {
                    'actor': principal['user_id'], 'ticket': ticket_id, 'plan': plan_id,
                    'decision': payload.decision, 'note': payload.note,
                    'actions': json.dumps([item.model_dump() for item in payload.actions])
                        if payload.actions is not None else None,
                    'correlation': correlation}).scalar_one()
        return result
    except Exception as exc:
        sqlstate, _, _, _ = safe_database_diagnostics(exc)
        logger.warning('grievance correlation_id=%s operation=staff_plan_review category=database sqlstate=%s',
                       correlation, sqlstate)
        status = 403 if sqlstate == '42501' else 409 if sqlstate == '40001' else 422 if sqlstate == '22023' else 503
        raise HTTPException(status_code=status, detail='The action plan could not be updated') from None


@app.post('/api/v1/staff/cases/{ticket_id}/comments', tags=['staff'])
def staff_add_comment(ticket_id: int, payload: StaffCommentRequest, request: Request, response: Response):
    check_identity_origin(request)
    response.headers['Cache-Control'] = 'no-store'
    principal = authenticated_staff_principal(request)
    correlation = uuid.uuid4()
    try:
        with engine.begin() as connection:
            connection.execute(text("SELECT set_config('grp.actor_user_id',:actor,true)"),
                               {'actor': str(principal['user_id'])})
            connection.execute(text('SELECT grp_api.add_staff_comment(:actor,:ticket,:comment,:visibility,:correlation)'), {
                'actor': principal['user_id'], 'ticket': ticket_id, 'comment': payload.comment_text,
                'visibility': payload.visibility, 'correlation': correlation})
        return {'status': 'recorded'}
    except Exception as exc:
        sqlstate, _, _, _ = safe_database_diagnostics(exc)
        logger.warning('grievance correlation_id=%s operation=staff_comment category=database sqlstate=%s',
                       correlation, sqlstate)
        raise HTTPException(status_code=403 if sqlstate == '42501' else 503,
                            detail='The update could not be recorded') from None


@app.post('/api/v1/identity/me', tags=['identity'])
def identity_update_profile(profile: ProfileUpdate, request: Request, response: Response):
    check_identity_origin(request)
    response.headers['Cache-Control'] = 'no-store'
    try:
        identity_service().update_profile(request.cookies.get('grp_session', ''), profile)
        return {'status': 'updated'}
    except IdentityFailure as exc:
        identity_error(exc)


@app.post('/api/v1/identity/email/challenges', tags=['identity'])
def email_challenge(request: Request):
    check_identity_origin(request)
    try:
        challenge = identity_service().begin_email_verification(request.cookies.get('grp_session', ''),
            request.client.host if request.client else 'unknown')
        return {'challenge_id': str(challenge)}
    except IdentityFailure as exc:
        identity_error(exc)


@app.post('/api/v1/identity/email/verify', tags=['identity'])
def email_verify(payload: EmailVerifyRequest, request: Request, response: Response):
    check_identity_origin(request)
    response.headers['Cache-Control'] = 'no-store'
    try:
        identity_service().verify_email(request.cookies.get('grp_session', ''), payload.challenge_id, payload.otp)
        return {'status': 'verified'}
    except IdentityFailure as exc:
        identity_error(exc)


@app.post('/api/v1/identity/logout', tags=['identity'])
def identity_logout(request: Request, response: Response):
    check_identity_origin(request)
    try:
        token = request.cookies.get('grp_session')
        if token:
            identity_service().logout(token)
        response.delete_cookie('grp_session', path='/', httponly=True, samesite='strict', secure=settings.app_env != 'development')
        response.headers['Cache-Control'] = 'no-store'
        return {'status': 'signed_out'}
    except IdentityFailure as exc:
        identity_error(exc)


def process_case_processing(actor: int, ticket_id: int) -> None:
    """Process only a citizen-approved case after the registration transaction commits."""
    if not settings.openrouter_external_grievance_allowed:
        correlation = uuid.uuid4()
        try:
            with engine.begin() as connection:
                connection.execute(text('SELECT grp_api.flag_case_internal_review(:actor,:ticket,:correlation,:reason)'), {
                    'actor': actor, 'ticket': ticket_id, 'correlation': correlation,
                    'reason': 'PROVIDER_UNAVAILABLE'})
        except Exception:
            logger.warning('grievance correlation_id=%s operation=privacy_gate category=review_persistence_failed', correlation)
        return
    correlation = uuid.uuid4()
    lease_id = uuid.uuid4()
    ai_started = False
    claimed = False
    try:
        with engine.begin() as connection:
            job = connection.execute(text('SELECT * FROM grp_api.claim_case_processing_job(:actor,:ticket,:lease)'),
                {'actor': actor, 'ticket': ticket_id, 'lease': lease_id}).mappings().first()
            if not job:
                return
            claimed = True
            allowed = connection.execute(text('SELECT grp_api.begin_ai_case_processing(:actor,:ticket,:correlation,:model)'), {
                'actor': actor, 'ticket': ticket_id, 'correlation': correlation,
                'model': settings.openrouter_planning_model}).scalar_one()
            ai_started = bool(allowed)
            if not allowed:
                connection.execute(text('SELECT grp_api.release_case_processing_job(:actor,:ticket,:lease,:category)'), {
                    'actor': actor, 'ticket': ticket_id, 'lease': lease_id, 'category': 'rate_limit'})
                return
        allowed_providers = [item.strip() for item in settings.openrouter_allowed_providers.split(',') if item.strip()]
        client = OpenRouterClient(settings.openrouter_api_key.get_secret_value(), settings.provider_timeout_seconds)
        with engine.connect() as connection:
            input_row = connection.execute(text('SELECT * FROM grp_api.get_worker_grievance_input(:actor,:ticket,:lease)'),
                {'actor': actor, 'ticket': ticket_id, 'lease': lease_id}).mappings().first()
        if not input_row:
            raise RuntimeError('worker_input_unavailable')
        narrative = job['narrative']
        if input_row['input_mode'] == 'VOICE':
            narrative = input_row['transcript_text'] or ''
            if not narrative:
                audio = bytes(input_row['content_bytes']) if input_row['content_bytes'] is not None else b''
                narrative = client.transcribe(settings.openrouter_stt_model, audio,
                    input_row['audio_format'], job['language_code'], allowed_providers).strip()
                with engine.begin() as connection:
                    narrative = connection.execute(text('''SELECT grp_api.store_worker_transcript(
                      :actor,:ticket,:lease,:correlation,:model,:transcript)'''), {
                        'actor': actor, 'ticket': ticket_id, 'lease': lease_id,
                        'correlation': uuid.uuid4(), 'model': settings.openrouter_stt_model,
                        'transcript': narrative}).scalar_one()
        initial_context = None
        with engine.connect() as connection:
            row = connection.execute(text('SELECT * FROM grp_api.case_route_context(:actor,:ticket)'),
                {'actor': actor, 'ticket': ticket_id}).mappings().first()
            if row:
                initial_context = dict(row)
        if not initial_context:
            raise RuntimeError('case_context_unavailable')

        def load_route_context() -> dict[str, object]:
            with engine.connect() as connection:
                row = connection.execute(text('SELECT * FROM grp_api.case_route_context(:actor,:ticket)'),
                    {'actor': actor, 'ticket': ticket_id}).mappings().first()
                if not row:
                    return {}
                route_context = dict(row)
                candidates = connection.execute(text('''SELECT * FROM grp_api.case_assignment_candidates(
                  :actor,:ticket)'''), {'actor': actor, 'ticket': ticket_id}).mappings().all()
                route_context['officers'] = [dict(candidate) for candidate in candidates]
                return route_context

        def load_geography_candidates(query: str | None):
            candidates: list[dict[str, object]] = []
            with engine.connect() as connection:
                if query and len(query.strip()) >= 2:
                    rows = connection.execute(text('''SELECT * FROM grp_api.search_my_incident_locations(
                      :actor,:query,:language)'''), {'actor': actor, 'query': query.strip(),
                        'language': job['language_code']}).mappings().all()
                    candidates.extend(dict(item) for item in rows)
                registered = connection.execute(text('''SELECT * FROM grp_api.get_my_registered_routing_area(
                  :actor,:language)'''), {'actor': actor, 'language': job['language_code']}).mappings().first()
            registered_ids: list[int] = []
            if registered:
                area_id = int(registered['area_id'])
                registered_ids.append(area_id)
                if not any(int(item.get('area_id', -1)) == area_id for item in candidates):
                    candidates.append({'area_id': area_id, 'label': registered['label'],
                                       'area_kind': registered['area_kind'], 'registered_address': True})
            return candidates[:100], registered_ids

        def persist_agent_result(agent_id: str, output: object) -> None:
            if agent_id == 'grievance_intake' and isinstance(output, IntakeAgentOutput):
                understanding = output.understanding
                with engine.begin() as connection:
                    connection.execute(text('''SELECT grp_api.complete_case_intake(
                      :actor,:ticket,:lease,:correlation,:model,:prompt,:title,:summary,:category,:confidence)'''), {
                        'actor': actor, 'ticket': ticket_id, 'lease': lease_id, 'correlation': uuid.uuid4(),
                        'model': settings.openrouter_extraction_model, 'prompt': INTAKE_PROMPT_VERSION,
                        'title': understanding.subject, 'summary': understanding.summary,
                        'category': understanding.issue_category_id, 'confidence': None})
            elif agent_id == 'geography' and isinstance(output, GeographyAgentOutput) and output.selected_area_id:
                with engine.begin() as connection:
                    stored = connection.execute(text('''SELECT grp_api.persist_case_routing_location(
                      :actor,:ticket,:lease,:correlation,:area,:source)'''), {
                        'actor': actor, 'ticket': ticket_id, 'lease': lease_id, 'correlation': uuid.uuid4(),
                        'area': output.selected_area_id, 'source': output.source}).scalar_one()
                if not stored:
                    raise RuntimeError('location_persistence_conflict')
        def record_agent_execution(items: list[dict[str, object]]) -> None:
            for item in items:
                logger.info('grievance correlation_id=%s operation=agent_execution agent_id=%s elapsed_ms=%s tool_calls=%s model_calls=%s',
                    correlation, item.get('agent_id', 'unknown'), item.get('elapsed_ms', 0),
                    item.get('tool_calls', 0), item.get('model_calls', 0))
        result = run_case_processing_agents(client=client,
            models={'supervisor': settings.openrouter_reasoning_model,
                    'intake': settings.openrouter_extraction_model,
                    'geography': settings.openrouter_extraction_model,
                    'routing': settings.openrouter_planning_model,
                    'planning': settings.openrouter_planning_model},
            providers=allowed_providers, correlation_id=str(correlation), ticket_id=ticket_id,
            narrative=narrative, title=job['title'], summary=job['summary'] or '',
            category_id=job['category_id'], location_area_id=job['incident_area_id'],
            language=job['language_code'], context=initial_context,
            geography_loader=load_geography_candidates, route_context_loader=load_route_context,
            result_handler=persist_agent_result,
            metadata_handler=record_agent_execution,
            reuse_intake=bool(job['summary'] and job['title'] != 'Citizen grievance'))
        recommendation = result.recommendation
        with engine.begin() as connection:
            completed = connection.execute(text('''SELECT * FROM grp_api.complete_case_processing_v2(
              :actor,:ticket,:lease,:correlation,:model,:prompt,:department,:officer,:priority,
              :related,:actions,:citizen_message,:officer_message,:requires_review,:recipient_role,:designation)'''), {
                'actor': actor, 'ticket': ticket_id, 'lease': lease_id, 'correlation': correlation,
                'model': settings.openrouter_planning_model, 'prompt': 'grp-case-processing-v1',
                'department': recommendation.lead_department_id, 'officer': recommendation.officer_user_id,
                'priority': recommendation.priority, 'related': recommendation.related_ticket_ids,
                'actions': json.dumps([item.model_dump() for item in recommendation.proposed_actions]),
                'citizen_message': recommendation.citizen_message, 'officer_message': recommendation.officer_message,
                'requires_review': recommendation.requires_human_review,
                'recipient_role': result.recipient_role_code, 'designation': result.designation_role_id}).mappings().one()
            connection.execute(text("SELECT grp_api.finish_ai_intake(:correlation,'SUCCESS')"),
                {'correlation': correlation})
        logger.info('grievance correlation_id=%s operation=case_processing category=complete state=%s',
                    correlation, completed['routing_state'])
    except ProviderError as exc:
        category = 'invalid_output' if exc.category in {'invalid_reference', 'invalid_output'} else 'provider_error'
        logger.warning('grievance correlation_id=%s operation=case_processing category=%s provider_status=%s',
            correlation, exc.category, exc.http_status if exc.http_status is not None else 'unavailable')
        _release_case_processing(actor, ticket_id, lease_id, category, claimed, ai_started, correlation)
    except Exception as exc:
        sqlstate, column_name, table_name, constraint_name = safe_database_diagnostics(exc)
        error_type = type(exc).__name__
        if not re.fullmatch(r'[A-Za-z][A-Za-z0-9]{0,63}', error_type):
            error_type = 'unknown'
        category = 'database' if sqlstate != 'unavailable' else 'workflow'
        frames = traceback.extract_tb(exc.__traceback__)
        site = frames[-1] if frames else None
        error_module = Path(site.filename).name if site else 'unavailable'
        error_function = site.name if site else 'unavailable'
        if not re.fullmatch(r'[A-Za-z0-9_.-]{1,64}', error_module):
            error_module = 'unavailable'
        if not re.fullmatch(r'[A-Za-z0-9_]{1,64}', error_function):
            error_function = 'unavailable'
        error_line = site.lineno if site and 1 <= site.lineno <= 100_000 else 'unavailable'
        logger.warning('grievance correlation_id=%s operation=case_processing category=%s error_type=%s sqlstate=%s column=%s table=%s constraint=%s error_module=%s error_function=%s error_line=%s',
            correlation, category, error_type, sqlstate, column_name, table_name, constraint_name,
            error_module, error_function, error_line)
        _release_case_processing(actor, ticket_id, lease_id, 'database_error', claimed, ai_started, correlation)


def _release_case_processing(actor: int, ticket_id: int, lease_id: uuid.UUID, category: str,
                             claimed: bool, ai_started: bool, correlation: uuid.UUID) -> None:
    try:
        with engine.begin() as connection:
            if claimed:
                connection.execute(text('SELECT grp_api.release_case_processing_job(:actor,:ticket,:lease,:category)'), {
                    'actor': actor, 'ticket': ticket_id, 'lease': lease_id, 'category': category})
            if ai_started:
                connection.execute(text("SELECT grp_api.finish_ai_intake(:correlation,'FAILED')"),
                    {'correlation': correlation})
    except Exception:
        logger.warning('grievance correlation_id=%s operation=case_processing_release category=audit_or_database_error', correlation)


def load_intake_candidates(actor: int, narrative: str, language: Literal['en','te']) -> dict:
    with engine.connect() as connection:
        return dict(connection.execute(text('SELECT * FROM grp_api.intake_reference_candidates(:actor,:narrative,:language)'),
            {'actor': actor, 'narrative': narrative, 'language': language}).mappings().one())


def store_intake_draft(actor: int, correlation: uuid.UUID, draft_id: uuid.UUID,
                       model: str, language: Literal['en','te'], result: IntakeUnderstanding) -> None:
    with engine.begin() as connection:
        connection.execute(text('''SELECT grp_api.store_intake_ai_draft(
          :actor,:draft,:correlation,:model,:prompt,:language,:category,:priority,:locations,:confidence)'''), {
            'actor': actor, 'draft': draft_id, 'correlation': correlation, 'model': model,
            'prompt': 'grp-intake-v2', 'language': language, 'category': result.issue_category_id,
            'priority': result.priority_recommendation, 'locations': result.location_candidate_ids,
            'confidence': None})


def ai_location_matches(actor: int, country_id: int, query: str | None, language: Literal['en','te']) -> list[dict]:
    if not query or len(query.strip()) < 2:
        return []
    with engine.connect() as connection:
        rows = connection.execute(text('''SELECT * FROM grp_api.search_incident_locations(
          :actor,:country,:query,:language)'''), {'actor': actor, 'country': country_id,
            'query': query.strip(), 'language': language}).mappings().all()
    return [dict(row) for row in rows]


@app.post('/api/v1/ai/intake/understanding', response_model=AIIntakeResponse, tags=['ai'])
def understand_intake(payload: AIIntakeRequest, request: Request, response: Response):
    response.headers['Cache-Control'] = 'no-store'
    check_identity_origin(request)
    try:
        actor = authenticated_citizen_principal(request)['user_id']
    except IdentityFailure as exc:
        identity_error(exc)
    if not payload.external_ai_consent:
        raise HTTPException(status_code=428, detail='AI processing consent is required')
    if not settings.openrouter_external_grievance_allowed:
        correlation = uuid.uuid4()
        category = 'synthetic_only' if settings.openrouter_synthetic_only else 'privacy_approval_pending'
        logger.warning('ai correlation_id=%s operation=intake_understanding category=%s', correlation, category)
        raise HTTPException(status_code=503, detail='AI assistance is unavailable')
    correlation = uuid.uuid4()
    model = settings.openrouter_extraction_model
    allowed = [item.strip() for item in settings.openrouter_allowed_providers.split(',') if item.strip()]
    try:
        references = load_intake_candidates(actor, payload.text, payload.language)
        with engine.begin() as connection:
            allowed_now = connection.execute(text('SELECT grp_api.begin_ai_intake(:actor,:correlation,:model)'),
                {'actor': actor, 'correlation': correlation, 'model': model}).scalar_one()
        if not allowed_now:
            raise HTTPException(status_code=429, detail='AI request limit reached')
    except HTTPException:
        raise
    except Exception:
        logger.warning('ai correlation_id=%s operation=begin category=audit_unavailable', correlation)
        raise HTTPException(status_code=503, detail='AI assistance is unavailable') from None
    try:
        provider = OpenRouterClient(settings.openrouter_api_key.get_secret_value(), settings.provider_timeout_seconds)
        graph = build_understanding_graph(provider, model, allowed)
        graph_result = graph.invoke({'correlation_id': str(correlation), 'intake_id': str(correlation),
            'processing_status': 'STARTED', 'text': payload.text.strip(), 'language_hint': payload.language,
            'categories': references['categories'], 'locations': references['locations'],
            'clarification_history': [item.model_dump() for item in payload.clarification_history]})
        result = graph_result['result']
        draft_id = uuid.uuid4()
        location_ids = result.location_candidate_ids
        recognized_language = result.language if result.language in ('en','te') else payload.language
        with engine.begin() as connection:
            connection.execute(text('''SELECT grp_api.store_intake_ai_draft(
              :actor,:draft,:correlation,:model,:prompt,:language,:category,:priority,:locations,:confidence)'''), {
                'actor': actor, 'draft': draft_id, 'correlation': correlation, 'model': model,
                'prompt': 'grp-intake-v2', 'language': recognized_language,
                'category': result.issue_category_id, 'priority': result.priority_recommendation,
                'locations': location_ids, 'confidence': None})
            connection.execute(text("SELECT grp_api.finish_ai_intake(:correlation,'SUCCESS')"),
                {'correlation': correlation})
    except ProviderError as exc:
        logger.warning('ai correlation_id=%s operation=intake_understanding category=%s provider_status=%s',
                       correlation, exc.category, exc.http_status if exc.http_status is not None else 'unavailable')
        try:
            with engine.begin() as connection:
                connection.execute(text("SELECT grp_api.finish_ai_intake(:correlation,'FAILED')"),
                                   {'correlation': correlation})
        except Exception:
            logger.warning('ai correlation_id=%s operation=finish category=audit_unavailable', correlation)
        raise HTTPException(status_code=503, detail='AI assistance is unavailable') from None
    except Exception:
        logger.warning('ai correlation_id=%s operation=intake_understanding category=workflow_error', correlation)
        try:
            with engine.begin() as connection:
                connection.execute(text("SELECT grp_api.finish_ai_intake(:correlation,'FAILED')"),
                                   {'correlation': correlation})
        except Exception:
            logger.warning('ai correlation_id=%s operation=finish category=audit_unavailable', correlation)
        raise HTTPException(status_code=503, detail='AI assistance is unavailable') from None
    response_data = result.model_dump()
    response_data['draft_id'] = draft_id
    response_data['transcript'] = graph_result.get('transcript', payload.text)
    response_data['location_matches'] = ai_location_matches(actor, references['country_id'],
        result.location_query, recognized_language)
    return response_data


@app.post('/api/v1/ai/intake/voice', response_model=AIIntakeResponse, tags=['ai'])
def understand_voice_intake(payload: AIVoiceIntakeRequest, request: Request, response: Response):
    response.headers['Cache-Control'] = 'no-store'
    check_identity_origin(request)
    try:
        actor = authenticated_citizen_principal(request)['user_id']
    except IdentityFailure as exc:
        identity_error(exc)
    if not payload.external_ai_consent:
        raise HTTPException(status_code=428, detail='AI processing consent is required')
    if not settings.openrouter_external_grievance_allowed:
        correlation = uuid.uuid4()
        category = 'synthetic_only' if settings.openrouter_synthetic_only else 'privacy_approval_pending'
        logger.warning('ai correlation_id=%s operation=voice_intake category=%s', correlation, category)
        raise HTTPException(status_code=503, detail='AI assistance is unavailable')
    try:
        audio = base64.b64decode(payload.audio_base64, validate=True)
    except ValueError:
        raise HTTPException(status_code=422, detail='Invalid audio recording') from None
    if not audio or len(audio)>10_000_000:
        raise HTTPException(status_code=413, detail='Audio recording is too large')
    voice_correlation, text_correlation = uuid.uuid4(), uuid.uuid4()
    voice_started = text_started = False
    model = settings.openrouter_extraction_model
    try:
        with engine.begin() as connection:
            voice_started = bool(connection.execute(text('''SELECT grp_api.begin_ai_auxiliary(
              :actor,:correlation,:model,'VOICE_TRANSCRIPTION')'''), {
                'actor': actor, 'correlation': voice_correlation, 'model': settings.openrouter_stt_model}).scalar_one())
            if voice_started:
                text_started = bool(connection.execute(text('SELECT grp_api.begin_ai_intake(:actor,:correlation,:model)'), {
                    'actor': actor, 'correlation': text_correlation, 'model': model}).scalar_one())
                if not text_started:
                    connection.execute(text("SELECT grp_api.finish_ai_intake(:correlation,'FAILED')"),
                        {'correlation': voice_correlation})
        if not voice_started or not text_started:
            raise HTTPException(status_code=429, detail='AI request limit reached')
        client = OpenRouterClient(settings.openrouter_api_key.get_secret_value(), settings.provider_timeout_seconds)
        allowed = [item.strip() for item in settings.openrouter_allowed_providers.split(',') if item.strip()]
        def reference_loader(transcript: str, language: Literal['en','te']):
            data = load_intake_candidates(actor, transcript, language)
            return data['categories'], data['locations']
        graph = build_voice_intake_graph(client, settings.openrouter_stt_model, model, allowed, reference_loader)
        graph_result = graph.invoke({'correlation_id': str(voice_correlation), 'intake_id': str(text_correlation),
            'processing_status': 'STARTED', 'audio': audio, 'audio_format': payload.audio_format,
            'language_hint': payload.language})
        result = graph_result['result']
        recognized_language = result.language if result.language in ('en','te') else payload.language
        references = load_intake_candidates(actor, graph_result['transcript'], recognized_language)
        draft_id = uuid.uuid4()
        with engine.begin() as connection:
            connection.execute(text('''SELECT grp_api.store_intake_ai_draft(
              :actor,:draft,:correlation,:model,:prompt,:language,:category,:priority,:locations,:confidence)'''), {
                'actor': actor, 'draft': draft_id, 'correlation': text_correlation, 'model': model,
                'prompt': 'grp-intake-v2', 'language': recognized_language, 'category': result.issue_category_id,
                'priority': result.priority_recommendation, 'locations': result.location_candidate_ids,
                'confidence': None})
            connection.execute(text("SELECT grp_api.finish_ai_intake(:correlation,'SUCCESS')"),
                {'correlation': text_correlation})
            connection.execute(text("SELECT grp_api.finish_ai_intake(:correlation,'SUCCESS')"),
                {'correlation': voice_correlation})
    except HTTPException:
        raise
    except ProviderError as exc:
        logger.warning('ai correlation_id=%s operation=voice_intake category=%s provider_status=%s',
            voice_correlation, exc.category, exc.http_status if exc.http_status is not None else 'unavailable')
        _finish_ai_failures((voice_correlation, text_correlation), (voice_started, text_started))
        raise HTTPException(status_code=503, detail='AI assistance is unavailable') from None
    except Exception:
        logger.warning('ai correlation_id=%s operation=voice_intake category=workflow_or_database_error', voice_correlation)
        _finish_ai_failures((voice_correlation, text_correlation), (voice_started, text_started))
        raise HTTPException(status_code=503, detail='AI assistance is unavailable') from None
    response_data = result.model_dump()
    response_data.update({'draft_id': draft_id, 'transcript': graph_result['transcript'],
        'location_matches': ai_location_matches(actor,references['country_id'],result.location_query,recognized_language)})
    return response_data


def _finish_ai_failures(correlations: tuple[uuid.UUID, uuid.UUID], started: tuple[bool, bool]) -> None:
    try:
        with engine.begin() as connection:
            for correlation, has_started in zip(correlations, started):
                if has_started:
                    connection.execute(text("SELECT grp_api.finish_ai_intake(:correlation,'FAILED')"),
                        {'correlation': correlation})
    except Exception:
        logger.warning('ai correlation_id=%s operation=finish category=audit_unavailable', correlations[0])


@app.post('/api/v1/ai/speech', tags=['ai'])
def synthesize_speech(payload: AISpeechRequest, request: Request, response: Response):
    response.headers['Cache-Control'] = 'no-store'
    check_identity_origin(request)
    try:
        actor = authenticated_citizen_principal(request)['user_id']
    except IdentityFailure as exc:
        identity_error(exc)
    if not payload.external_ai_consent:
        raise HTTPException(status_code=428, detail='AI processing consent is required')
    if not settings.openrouter_external_grievance_allowed:
        correlation = uuid.uuid4()
        category = 'synthetic_only' if settings.openrouter_synthetic_only else 'privacy_approval_pending'
        logger.warning('ai correlation_id=%s operation=speech_synthesis category=%s', correlation, category)
        raise HTTPException(status_code=503, detail='AI speech is unavailable')
    voice = settings.openrouter_tts_voice_te if payload.language=='te' else settings.openrouter_tts_voice_en
    if not voice.strip():
        raise HTTPException(status_code=503, detail='AI speech is unavailable')
    correlation = uuid.uuid4()
    started = False
    try:
        with engine.begin() as connection:
            started = bool(connection.execute(text("SELECT grp_api.begin_ai_auxiliary(:actor,:correlation,:model,'SPEECH_SYNTHESIS')"), {
                'actor': actor, 'correlation': correlation, 'model': settings.openrouter_tts_model}).scalar_one())
        if not started:
            raise HTTPException(status_code=429, detail='AI request limit reached')
        client = OpenRouterClient(settings.openrouter_api_key.get_secret_value(), settings.provider_timeout_seconds)
        allowed = [item.strip() for item in settings.openrouter_allowed_providers.split(',') if item.strip()]
        graph = build_speech_graph(client, settings.openrouter_tts_model, voice, allowed)
        audio = graph.invoke({'correlation_id': str(correlation), 'text': payload.text})['result'].audio
        with engine.begin() as connection:
            connection.execute(text("SELECT grp_api.finish_ai_intake(:correlation,'SUCCESS')"), {'correlation': correlation})
        return Response(content=audio, media_type='audio/mpeg', headers={'Cache-Control':'no-store'})
    except HTTPException:
        raise
    except ProviderError as exc:
        logger.warning('ai correlation_id=%s operation=speech_synthesis category=%s provider_status=%s',
            correlation, exc.category, exc.http_status if exc.http_status is not None else 'unavailable')
        _finish_ai_failures((correlation, correlation), (started, False))
        raise HTTPException(status_code=503, detail='AI speech is unavailable') from None
    except Exception:
        logger.warning('ai correlation_id=%s operation=speech_synthesis category=provider_or_audit_error', correlation)
        _finish_ai_failures((correlation, correlation), (started, False))
        raise HTTPException(status_code=503, detail='AI speech is unavailable') from None


@app.post('/api/v1/grievances', tags=['grievances'])
def submit_grievance(payload: GrievanceSubmitRequest, request: Request, response: Response):
    check_identity_origin(request)
    response.headers['Cache-Control'] = 'no-store'
    try:
        actor = authenticated_citizen_principal(request)['user_id']
    except IdentityFailure as exc:
        identity_error(exc)
    normalized = payload.model_dump(mode='json')
    digest = hashlib.sha256(json.dumps(normalized, sort_keys=True, ensure_ascii=False,
                                       separators=(',', ':')).encode('utf-8')).digest()
    correlation = uuid.uuid4()
    location_source = payload.location_source or (
        'CITIZEN_SELECTED' if payload.incident_area_id is not None else 'UNRESOLVED')
    attachment_content = _decode_attachment(payload.attachment) if payload.attachment else None
    voice_content = _decode_voice_input(payload)
    try:
        with engine.begin() as connection:
            row = connection.execute(text('''SELECT * FROM grp_api.create_grievance_v2(
                :actor,:correlation,:key,:digest,:draft,:title,:description,:language,:area,
                :location_source,:input_mode,:channel,:summary,:ai_consent)'''), {
                'actor': actor, 'correlation': correlation, 'key': payload.idempotency_key,
                'digest': digest, 'draft': payload.ai_draft_id,
                'title': payload.title.strip() if payload.title else None,
                'description': (payload.description.strip() if payload.description else
                                'Voice grievance recording received.'), 'language': payload.language,
                'area': payload.incident_area_id, 'location_source': location_source,
                'input_mode': payload.input_mode, 'summary': payload.confirmed_summary,
                'ai_consent': payload.external_ai_consent,
                'channel': payload.source_channel}).mappings().one()
            if voice_content and row['created']:
                audio_bytes, audio_type = voice_content
                connection.execute(text('''SELECT grp_api.store_citizen_voice_input(
                  :actor,:correlation,:ticket,:format,:content_type,:content,:digest)'''), {
                    'actor': actor, 'correlation': correlation, 'ticket': row['ticket_id'],
                    'format': payload.audio_format, 'content_type': audio_type,
                    'content': audio_bytes, 'digest': hashlib.sha256(audio_bytes).digest()})
            if payload.attachment and attachment_content and row['created']:
                connection.execute(text('''SELECT grp_api.add_citizen_attachment(
                    :actor,:correlation,:ticket,:name,:content_type,:content,:digest)'''), {
                    'actor': actor, 'correlation': correlation, 'ticket': row['ticket_id'],
                    'name': payload.attachment.file_name, 'content_type': payload.attachment.content_type,
                    'content': attachment_content[0], 'digest': attachment_content[1]})
            if row['created'] and not payload.external_ai_consent:
                connection.execute(text('SELECT grp_api.flag_case_internal_review(:actor,:ticket,:correlation,:reason)'), {
                    'actor': actor, 'ticket': row['ticket_id'], 'correlation': correlation,
                    'reason': 'AI_CONSENT_NOT_PROVIDED'})
        return {'ticket_id': row['ticket_id'], 'ticket_number': row['ticket_number'],
                'created': row['created'], 'status': 'OPEN', 'routing_state': row['routing_state'],
                'attachment_stored': bool(payload.attachment)}
    except Exception as exc:
        sqlstate, column_name, table_name, constraint_name = safe_database_diagnostics(exc)
        if sqlstate == '22023':
            raise HTTPException(status_code=409, detail='Submission key conflicts with another request') from None
        if sqlstate in {'23514', '23503'}:
            raise HTTPException(status_code=422, detail='Choose a valid service location') from None
        logger.warning('grievance correlation_id=%s operation=submit category=database sqlstate=%s column=%s table=%s constraint=%s',
                       correlation, sqlstate, column_name, table_name, constraint_name)
        raise HTTPException(status_code=503, detail='Unable to submit grievance') from None


@app.get('/api/v1/grievances', response_model=list[GrievanceRecord], tags=['grievances'])
def list_citizen_grievances(request: Request, response: Response,
                            language: Literal['en', 'te'] = 'en'):
    response.headers['Cache-Control'] = 'no-store'
    try:
        actor = authenticated_citizen_principal(request)['user_id']
        with engine.connect() as connection:
            rows = connection.execute(text('SELECT * FROM grp_api.list_citizen_grievances_v2(:actor,:language)'),
                                      {'actor': actor, 'language': language}).mappings().all()
        return [GrievanceRecord.model_validate(dict(row)) for row in rows]
    except IdentityFailure as exc:
        identity_error(exc)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=503, detail='Unable to load grievances') from None


@app.get('/api/v1/identity/messages', response_model=list[CitizenMessage], tags=['identity'])
def list_citizen_messages(request: Request, response: Response):
    response.headers['Cache-Control'] = 'no-store'
    try:
        actor = authenticated_citizen_principal(request)['user_id']
        with engine.connect() as connection:
            rows = connection.execute(text('SELECT * FROM grp_api.list_citizen_messages(:actor)'),
                {'actor': actor}).mappings().all()
        return [CitizenMessage.model_validate(dict(row)) for row in rows]
    except IdentityFailure as exc:
        identity_error(exc)
    except HTTPException:
        raise
    except Exception:
        correlation = uuid.uuid4()
        logger.warning('identity correlation_id=%s operation=citizen_messages category=database_unavailable', correlation)
        raise HTTPException(status_code=503, detail='Messages are unavailable') from None


@app.get('/api/v1/geography/search', response_model=list[LocationSearchResult], tags=['geography'])
def search_incident_locations(request: Request, response: Response,
                              query: str = Query(min_length=2, max_length=160),
                              language: Literal['en','te'] = 'en'):
    response.headers['Cache-Control'] = 'no-store'
    try:
        actor = authenticated_citizen_principal(request)['user_id']
        with engine.connect() as connection:
            rows = connection.execute(text('SELECT * FROM grp_api.search_my_incident_locations(:actor,:query,:language)'),
                {'actor': actor, 'query': query.strip(), 'language': language}).mappings().all()
        return [LocationSearchResult.model_validate(dict(row)) for row in rows]
    except IdentityFailure as exc:
        identity_error(exc)
    except HTTPException:
        raise
    except Exception:
        correlation = uuid.uuid4()
        logger.warning('grievance correlation_id=%s operation=location_search category=reference_lookup_error', correlation)
        raise HTTPException(status_code=503, detail='Incident locations are unavailable') from None


@app.post('/api/v1/grievances/{ticket_id}/location', tags=['grievances'])
def confirm_grievance_location(ticket_id: int, payload: LocationConfirmationRequest,
                               request: Request, response: Response):
    check_identity_origin(request)
    response.headers['Cache-Control'] = 'no-store'
    try:
        actor = authenticated_citizen_principal(request)['user_id']
    except IdentityFailure as exc:
        identity_error(exc)
    correlation = uuid.uuid4()
    try:
        with engine.begin() as connection:
            connection.execute(text('SELECT grp_api.confirm_grievance_location(:actor,:ticket,:area,:correlation)'), {
                'actor': actor, 'ticket': ticket_id, 'area': payload.area_id, 'correlation': correlation})
        return {'status': 'location_confirmed', 'routing_state': 'PENDING_ROUTING'}
    except Exception as exc:
        sqlstate = getattr(getattr(exc, 'orig', None), 'sqlstate', None)
        logger.warning('grievance correlation_id=%s operation=location_confirmation category=database sqlstate=%s',
            correlation, sqlstate if isinstance(sqlstate, str) and len(sqlstate)==5 else 'unavailable')
        if sqlstate in {'42501','23514'}:
            raise HTTPException(status_code=422, detail='Choose a valid location for this grievance') from None
        if sqlstate == '22023':
            raise HTTPException(status_code=409, detail='This grievance is not awaiting location confirmation') from None
        raise HTTPException(status_code=503, detail='Unable to confirm the incident location') from None


@app.post('/api/v1/grievances/{ticket_id}/attachments', tags=['grievances'])
def add_grievance_attachment(ticket_id: int, payload: AttachmentRequest,
                             request: Request, response: Response):
    check_identity_origin(request)
    response.headers['Cache-Control'] = 'no-store'
    try:
        actor = authenticated_citizen_principal(request)['user_id']
    except IdentityFailure as exc:
        identity_error(exc)
    correlation = uuid.uuid4()
    content, digest = _decode_attachment(payload)
    try:
        with engine.begin() as connection:
            attachment_id = connection.execute(text('''SELECT grp_api.add_citizen_attachment(
              :actor,:correlation,:ticket,:name,:content_type,:content,:digest)'''), {
                'actor': actor, 'correlation': correlation, 'ticket': ticket_id,
                'name': payload.file_name, 'content_type': payload.content_type,
                'content': content, 'digest': digest}).scalar_one()
        return {'status':'stored','attachment_id':attachment_id}
    except Exception as exc:
        sqlstate = getattr(getattr(exc, 'orig', None), 'sqlstate', None)
        logger.warning('grievance correlation_id=%s operation=attachment_upload category=database sqlstate=%s',
            correlation, sqlstate if isinstance(sqlstate, str) and len(sqlstate)==5 else 'unavailable')
        if sqlstate in {'42501','23503'}:
            raise HTTPException(status_code=404, detail='Grievance attachment is unavailable') from None
        if sqlstate in {'22023','23514'}:
            raise HTTPException(status_code=422, detail='Invalid grievance attachment') from None
        raise HTTPException(status_code=503, detail='Unable to save this attachment') from None


@app.get('/api/v1/geography/countries', response_model=list[CountryOption], tags=['geography'])
def list_countries():
    try:
        with engine.connect() as connection:
            rows = connection.execute(text('''SELECT country_id AS id, country_code AS code, country_name AS label
                FROM grp.countries WHERE is_active IS TRUE AND is_service_country IS TRUE
                ORDER BY country_name, country_id''')).mappings().all()
            return [CountryOption.model_validate(row) for row in rows]
    except Exception:
        raise HTTPException(status_code=503, detail='Geographic reference data is unavailable') from None


@app.get('/api/v1/geography/areas', response_model=list[AreaOption], tags=['geography'])
def list_areas(country_id: int = Query(gt=0), parent_id: int | None = Query(default=None, gt=0),
               language: Literal['en', 'te'] = 'en'):
    try:
        with engine.connect() as connection:
            rows = connection.execute(text('''SELECT area_id AS id, country_id, parent_area_id AS parent_id,
                area_kind AS kind, CASE WHEN :language = 'te' THEN
                COALESCE(NULLIF(BTRIM(name_te),''), NULLIF(BTRIM(name_en),''), 'పేరు లేని ప్రాంతం (ID ' || area_id || ')')
                ELSE COALESCE(NULLIF(BTRIM(name_en),''), 'Unnamed area (ID ' || area_id || ')') END AS label FROM grp.geo_areas
                WHERE country_id = :country_id AND parent_area_id IS NOT DISTINCT FROM :parent_id
                AND is_active IS TRUE AND EXISTS (SELECT 1 FROM grp.countries c
                  WHERE c.country_id = grp.geo_areas.country_id AND c.is_active IS TRUE
                    AND c.is_service_country IS TRUE) ORDER BY name_en, area_id'''),
                {'country_id': country_id, 'parent_id': parent_id, 'language': language}).mappings().all()
            return [AreaOption.model_validate(row) for row in rows]
    except Exception:
        raise HTTPException(status_code=503, detail='Geographic reference data is unavailable') from None


@app.get("/health/live", tags=["health"])
def live():
    return {"status": "alive"}


@app.get("/health/ready", tags=["health"])
def ready():
    if not schema_ready(engine):
        raise HTTPException(status_code=503, detail="Database or migration readiness unavailable")
    return {"status": "ready", "database": "ready"}


@app.get("/health/workers", tags=["health"])
def grievance_worker_health():
    correlation = uuid.uuid4()
    try:
        with engine.connect() as connection:
            workers = connection.execute(text("SELECT * FROM grp_api.grievance_worker_health()"))\
                .mappings().all()
        healthy = bool(workers) and all(bool(worker["healthy"]) for worker in workers)
        return {"status": "ready" if healthy else "unavailable", "workers": [
            {"name": worker["worker_name"], "state": worker["worker_state"],
             "last_seen_at": worker["last_seen_at"], "healthy": bool(worker["healthy"])}
            for worker in workers]}
    except Exception:
        logger.warning("grievance correlation_id=%s operation=worker_health category=database_unavailable", correlation)
        raise HTTPException(status_code=503, detail="Worker health is unavailable") from None


def runtime_status():
    database = "unavailable"
    liquibase = "unavailable"
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT ticket_id, current_status FROM grp.tickets LIMIT 0"))
            database = "ready"
            liquibase = "tracking" if connection.execute(
                text("SELECT grp.runtime_migration_ready()")
            ).scalar_one() else "unavailable"
    except Exception:
        pass
    return RuntimeStatus(api="ready", database=database, liquibase=liquibase,
                         workflow="ready" if WORKFLOW is not None else "unavailable",
                         provider="openrouter" if settings.openrouter_enabled else "deterministic-mock",
                         content_ai=("synthetic_only" if settings.openrouter_synthetic_only
                                     else "ready" if settings.openrouter_external_grievance_allowed
                                     else "approval_pending" if settings.openrouter_enabled else "unavailable"))


def intake_preview(payload: IntakePreview):
    try:
        return run_workflow(payload.text, payload.language)
    except ValueError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


if settings.app_env == "development":
    app.add_api_route("/api/v1/runtime/status", runtime_status, methods=["GET"],
                      response_model=RuntimeStatus, tags=["runtime"])
    app.add_api_route("/api/v1/intake/preview", intake_preview, methods=["POST"],
                      response_model=WorkflowResult, tags=["workflow"])

    @app.post("/api/v1/dev/openrouter/synthetic-smoke", tags=["development"])
    def openrouter_synthetic_smoke(request: Request, response: Response):
        """Exercise the configured provider using a fixed fictional narrative only."""
        response.headers["Cache-Control"] = "no-store"
        try:
            caller = ipaddress.ip_address(request.client.host if request.client else "")
        except ValueError:
            raise HTTPException(status_code=404, detail="Not found") from None
        if not caller.is_loopback:
            raise HTTPException(status_code=404, detail="Not found")
        if not (settings.openrouter_enabled and settings.openrouter_api_key
                and settings.openrouter_synthetic_only):
            raise HTTPException(status_code=503, detail="Synthetic AI verification is unavailable")
        correlation = uuid.uuid4()
        try:
            SMOKE_ATTEMPT_MARKER.parent.mkdir(exist_ok=True)
            with SMOKE_ATTEMPT_MARKER.open('x', encoding='ascii') as marker:
                marker.write(str(correlation))
        except FileExistsError:
            raise HTTPException(status_code=429, detail="Synthetic AI verification was already attempted") from None
        except OSError:
            logger.warning("ai correlation_id=%s operation=synthetic_smoke category=attempt_guard_unavailable", correlation)
            raise HTTPException(status_code=503, detail="Synthetic AI verification is unavailable") from None
        try:
            client = OpenRouterClient(settings.openrouter_api_key.get_secret_value(),
                                      settings.provider_timeout_seconds)
            graph = build_understanding_graph(client, settings.openrouter_extraction_model, [])
            result = graph.invoke({
                "text": "In the fictional village of Nalluru, a public drinking-water pipe leaks beside the school gate. The leak has continued for two days and nearby households receive less water.",
                "language_hint": "en",
                "categories": [],
                "locations": [],
                "correlation_id": str(correlation),
                "processing_status": "STARTED",
            })["result"]
            logger.info("ai correlation_id=%s operation=synthetic_smoke category=success provider_status=%s",
                        correlation, client.last_http_status if client.last_http_status is not None else "accepted")
            return {"provider": "openrouter", "correlation_id": str(correlation),
                    "model": settings.openrouter_extraction_model, "result": result.model_dump()}
        except ProviderError as exc:
            logger.warning("ai correlation_id=%s operation=synthetic_smoke category=%s provider_status=%s",
                           correlation, exc.category,
                           exc.http_status if exc.http_status is not None else "unavailable")
            raise HTTPException(status_code=503, detail="Synthetic AI verification failed") from None
        except Exception as exc:
            error_type = type(exc).__name__
            if not re.fullmatch(r"[A-Za-z][A-Za-z0-9]{0,63}", error_type):
                error_type = "unavailable"
            logger.warning("ai correlation_id=%s operation=synthetic_smoke category=workflow_error error_type=%s",
                           correlation, error_type)
            raise HTTPException(status_code=503, detail="Synthetic AI verification failed") from None

    @app.post("/api/v1/runtime/workflow", response_model=WorkflowResult, tags=["runtime"])
    def runtime_workflow(payload: IntakePreview):
        return intake_preview(payload)

    @app.post("/api/v1/dev/workflow", response_model=WorkflowResult, tags=["development"])
    def development_workflow(payload: IntakePreview):
        return intake_preview(payload)
