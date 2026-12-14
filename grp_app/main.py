from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from typing import Literal
import hashlib
import json
import logging
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import text

from grp_app.database import make_engine, schema_ready
from grp_app.settings import settings
from grp_app.workflow import WORKFLOW, WorkflowResult, run_workflow
from grp_app.citizen_identity import CitizenIdentity, IdentityFailure
from grp_app.identity_contracts import ProfileUpdate, RegistrationRequest, normalize_email, normalize_mobile
from grp_app.providers import MSG91Client
from grp_app.providers import OpenRouterClient, ProviderError
from grp_app.intake_ai import IntakeUnderstanding, build_understanding_graph
import base64
import ipaddress
import uuid

engine = make_engine()
logger = logging.getLogger('uvicorn.error')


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


class GrievanceSubmitRequest(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    idempotency_key: uuid.UUID
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=10000)
    language: Literal['en', 'te']
    incident_area_id: int = Field(gt=0)
    source_channel: Literal['WEB', 'MOBILE']


class GrievanceRecord(BaseModel):
    ticket_id: int
    ticket_number: str
    title: str
    current_status: str
    created_at: datetime
    description: str
    language_code: str
    incident_area_id: int
    area_label: str


class AIIntakeRequest(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=5000)
    language: Literal['en', 'te']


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
    work_queue: list[StaffQueueItem]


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
    raise HTTPException(status_code=code, detail='Unable to complete the request') from None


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
        landing = 'citizen'
        if principal['user_type'] == '2':
            roles = set(read_application_access(principal['user_id'])['roles'])
            landing = next((route for role, route in (('ADMINISTRATOR','administrator'),
                ('SUPERVISOR','supervisor'),('OFFICER','officer')) if role in roles), '')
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
    if principal['user_type'] != '2':
        audit_bootstrap_denial(correlation)
        raise HTTPException(status_code=403, detail='Access is not permitted')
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
    try:
        principal = identity_service().principal(request.cookies.get('grp_session', ''))
    except IdentityFailure as exc:
        identity_error(exc)
    if principal['user_type'] != '2':
        raise HTTPException(status_code=403, detail='Access is not permitted')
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
            return StaffDashboard(**dashboard, preferred_language=principal['preferred_language'], **access,
                                  work_queue=[StaffQueueItem(**item) for item in queue])
    except HTTPException:
        raise
    except Exception:
        logger.warning('identity correlation_id=%s operation=staff_dashboard category=authorization_unavailable', correlation)
        raise HTTPException(status_code=503, detail='Unable to complete the request') from None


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


@app.post('/api/v1/ai/intake/understanding', response_model=IntakeUnderstanding, tags=['ai'])
def understand_intake(payload: AIIntakeRequest, request: Request, response: Response):
    response.headers['Cache-Control'] = 'no-store'
    check_identity_origin(request)
    if not settings.openrouter_enabled or not settings.openrouter_api_key:
        raise HTTPException(status_code=503, detail='AI assistance is unavailable')
    try:
        actor = identity_service().profile(request.cookies.get('grp_session', ''))['user_id']
    except IdentityFailure as exc:
        identity_error(exc)
    correlation = uuid.uuid4()
    model = settings.openrouter_extraction_model
    allowed = [item.strip() for item in settings.openrouter_allowed_providers.split(',') if item.strip()]
    try:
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
        result = graph.invoke({'text': payload.text.strip()})['result']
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
    try:
        with engine.begin() as connection:
            connection.execute(text("SELECT grp_api.finish_ai_intake(:correlation,'SUCCESS')"),
                               {'correlation': correlation})
    except Exception:
        logger.warning('ai correlation_id=%s operation=finish category=audit_unavailable', correlation)
        raise HTTPException(status_code=503, detail='AI assistance is unavailable') from None
    return result


@app.post('/api/v1/grievances', tags=['grievances'])
def submit_grievance(payload: GrievanceSubmitRequest, request: Request, response: Response):
    check_identity_origin(request)
    response.headers['Cache-Control'] = 'no-store'
    try:
        actor = identity_service().profile(request.cookies.get('grp_session', ''))['user_id']
    except IdentityFailure as exc:
        identity_error(exc)
    normalized = payload.model_dump(mode='json')
    digest = hashlib.sha256(json.dumps(normalized, sort_keys=True, ensure_ascii=False,
                                       separators=(',', ':')).encode('utf-8')).digest()
    correlation = uuid.uuid4()
    try:
        with engine.begin() as connection:
            row = connection.execute(text('''SELECT * FROM grp_api.create_grievance(
                :actor,:correlation,:key,:digest,:title,:description,:language,:area,:channel)'''), {
                'actor': actor, 'correlation': correlation, 'key': payload.idempotency_key,
                'digest': digest, 'title': payload.title.strip(), 'description': payload.description.strip(),
                'language': payload.language, 'area': payload.incident_area_id,
                'channel': payload.source_channel}).mappings().one()
        return {'ticket_id': row['ticket_id'], 'ticket_number': row['ticket_number'],
                'created': row['created'], 'status': 'OPEN'}
    except Exception as exc:
        sqlstate = getattr(getattr(exc, 'orig', None), 'sqlstate', None)
        if sqlstate == '22023':
            raise HTTPException(status_code=409, detail='Submission key conflicts with another request') from None
        if sqlstate in {'23514', '23503'}:
            raise HTTPException(status_code=422, detail='Choose a valid service location') from None
        logger.warning('grievance correlation_id=%s operation=submit category=database sqlstate=%s',
                       correlation, sqlstate if isinstance(sqlstate, str) and len(sqlstate) == 5 else 'unavailable')
        raise HTTPException(status_code=503, detail='Unable to submit grievance') from None


@app.get('/api/v1/grievances', response_model=list[GrievanceRecord], tags=['grievances'])
def list_citizen_grievances(request: Request, response: Response,
                            language: Literal['en', 'te'] = 'en'):
    response.headers['Cache-Control'] = 'no-store'
    try:
        actor = identity_service().profile(request.cookies.get('grp_session', ''))['user_id']
        with engine.connect() as connection:
            rows = connection.execute(text('SELECT * FROM grp_api.list_citizen_grievances(:actor,:language)'),
                                      {'actor': actor, 'language': language}).mappings().all()
        return [GrievanceRecord.model_validate(dict(row)) for row in rows]
    except IdentityFailure as exc:
        identity_error(exc)
    except Exception:
        raise HTTPException(status_code=503, detail='Unable to load grievances') from None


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
                         provider="openrouter" if settings.openrouter_enabled else "deterministic-mock")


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

    @app.post("/api/v1/runtime/workflow", response_model=WorkflowResult, tags=["runtime"])
    def runtime_workflow(payload: IntakePreview):
        return intake_preview(payload)

    @app.post("/api/v1/dev/workflow", response_model=WorkflowResult, tags=["development"])
    def development_workflow(payload: IntakePreview):
        return intake_preview(payload)
