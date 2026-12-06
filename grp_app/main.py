from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import text

from grp_app.database import make_engine, schema_ready
from grp_app.settings import settings
from grp_app.workflow import WORKFLOW, WorkflowResult, run_workflow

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
)


class IntakePreview(BaseModel):
    text: str = Field(min_length=3, max_length=5000)
    language: Literal["en", "te"]


class RuntimeStatus(BaseModel):
    api: Literal["ready"]
    database: Literal["ready", "unavailable"]
    liquibase: Literal["tracking", "unavailable"]
    workflow: Literal["ready", "unavailable"]
    provider: Literal["deterministic-mock"]


@app.get("/health/live", tags=["health"])
def live():
    return {"status": "alive"}


@app.get("/health/ready", tags=["health"])
def ready():
    if not schema_ready(engine):
        raise HTTPException(status_code=503, detail="Database unavailable or required schema missing")
    return {"status": "ready", "database": "ready"}


@app.get("/api/v1/runtime/status", response_model=RuntimeStatus, tags=["runtime"])
def runtime_status():
    database = "unavailable"
    liquibase = "unavailable"
    try:
        with engine.connect() as connection:
            database = "ready" if connection.execute(
                text("SELECT to_regclass('grp.tickets') IS NOT NULL")
            ).scalar_one() else "unavailable"
            liquibase = "tracking" if connection.execute(
                text("SELECT EXISTS (SELECT 1 FROM pg_tables WHERE schemaname = 'liquibase' AND lower(tablename) = 'databasechangelog')")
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
    app.add_api_route("/api/v1/intake/preview", intake_preview, methods=["POST"],
                      response_model=WorkflowResult, tags=["workflow"])

    @app.post("/api/v1/runtime/workflow", response_model=WorkflowResult, tags=["runtime"])
    def runtime_workflow(payload: IntakePreview):
        return intake_preview(payload)

    @app.post("/api/v1/dev/workflow", response_model=WorkflowResult, tags=["development"])
    def development_workflow(payload: IntakePreview):
        return intake_preview(payload)
