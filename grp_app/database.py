from __future__ import annotations

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from grp_app.settings import settings


def database_url() -> str:
    return settings.database_url


def make_engine(url: str | None = None) -> Engine:
    return create_engine(url or database_url(), pool_pre_ping=True, connect_args={"connect_timeout": 2})


def schema_ready(engine: Engine) -> bool:
    try:
        with engine.connect() as connection:
            return connection.execute(text("SELECT to_regclass('grp.tickets') IS NOT NULL")).scalar_one()
    except Exception:
        return False
