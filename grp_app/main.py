from __future__ import annotations

from contextlib import AsyncExitStack, asynccontextmanager
import asyncio

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.responses import JSONResponse
import httpx
import logging


from grp_app.api.geography import router as geography_router
from grp_app.api.auth import router as auth_router
from grp_app.api.users import router as users_router
from grp_app.api.staff import router as staff_router
from grp_app.api.grievances import router as grievances_router
from grp_app.api.health import router as health_router
from grp_app.api.body_limit import BodyLimitMiddleware
from grp_app.auth.login import LoginService
from grp_app.config import AppConfig
from grp_app.db.connection import create_pool
from grp_app.db.repositories.routing import RoutingPersistence
from grp_app.db.repositories import challenges
from grp_app.db.repositories.challenges import RateLimited
from grp_app.storage.local import LocalStorage
from grp_app.tools.registry import ControlledTools
from grp_app.runtime.checkpoints import CheckpointFactory
from grp_app.runtime.worker import IntegratedWorker
from grp_app.runtime.authorization import GrievanceRunSelector
from grp_app.agents.supervisor.graph import SupervisorExecutor
from grp_app.agents.registry import Stage2Registry
from grp_app.providers.msg91 import AsyncMsg91
from grp_app.providers.openrouter import AsyncOpenRouter, GrievancePolicy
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
        grievance_policy = GrievancePolicy(
            base64.b64decode(config.identity_binding_hmac_key.get_secret_value(), altchars=b"-_")
        )
        application.state.openrouter = AsyncOpenRouter(
            application.state.http_client,
            config.openrouter_api_key.get_secret_value(),
            config.openrouter_reasoning_model,
            config.openrouter_stt_model,
            grievance_policy,
            reasoning_provider=config.openrouter_reasoning_provider,
        )
        application.state.agents = Stage2Registry(
            application.state.openrouter, application.state.tools
        )
        application.state.file_storage = LocalStorage()
        application.state.executor = SupervisorExecutor(
            pool,
            grievance_policy,
            application.state.agents,
            application.state.routing,
            application.state.file_storage,
        )
        application.state.audio_validation = asyncio.Semaphore(1)
        application.state.worker = IntegratedWorker(
            pool,
            application.state.checkpoints,
            application.state.executor,
            candidate_selector=GrievanceRunSelector(pool),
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


app.include_router(geography_router)

app.include_router(auth_router)
app.include_router(users_router)
app.include_router(staff_router)
app.include_router(grievances_router)
app.include_router(health_router)
