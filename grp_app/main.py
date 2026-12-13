from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import text

from grp_app.database import make_engine, schema_ready
from grp_app.settings import settings
from grp_app.workflow import WORKFLOW, WorkflowResult, run_workflow
from grp_app.citizen_identity import CitizenIdentity, IdentityFailure
from grp_app.identity_contracts import ProfileUpdate, RegistrationRequest
from grp_app.providers import MSG91Client
import base64
import uuid

engine = make_engine()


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
    return await request_validation_exception_handler(request, exc)


class IntakePreview(BaseModel):
    text: str = Field(min_length=3, max_length=5000)
    language: Literal["en", "te"]


class RuntimeStatus(BaseModel):
    api: Literal["ready"]
    database: Literal["ready", "unavailable"]
    liquibase: Literal["tracking", "unavailable"]
    workflow: Literal["ready", "unavailable"]
    provider: Literal["deterministic-mock"]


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
    try:
        token = identity_service().login(payload.challenge_id, payload.contact, payload.otp)
        response.set_cookie('grp_session', token, max_age=8 * 3600, httponly=True,
                            secure=settings.app_env != 'development', samesite='strict', path='/')
        response.headers['Cache-Control'] = 'no-store'
        return {'status': 'authenticated', 'landing': 'citizen'}
    except IdentityFailure as exc:
        identity_error(exc)


@app.get('/api/v1/identity/me', tags=['identity'])
def identity_profile(request: Request, response: Response):
    response.headers['Cache-Control'] = 'no-store'
    try:
        return identity_service().profile(request.cookies.get('grp_session', ''))
    except IdentityFailure as exc:
        identity_error(exc)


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
                         provider="deterministic-mock")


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
