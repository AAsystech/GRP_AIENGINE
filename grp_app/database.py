from __future__ import annotations

import ipaddress
import os
from urllib.parse import unquote, urlsplit

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from grp_app.settings import settings


_POSTGRES_TARGET_ENV = (
    "PGHOST",
    "PGHOSTADDR",
    "PGPORT",
    "PGDATABASE",
    "PGSERVICE",
    "PGSERVICEFILE",
    "PGSYSCONFDIR",
    "PGLOADBALANCEHOSTS",
    "PGTARGETSESSIONATTRS",
)


def database_url() -> str:
    return settings.database_url


def make_engine(url: str | None = None) -> Engine:
    target = url or database_url()
    assert_local_database_url(target)
    return create_engine(target, pool_pre_ping=True, connect_args={"connect_timeout": 2})


def assert_local_database_url(url: str) -> None:
    """Reject connection-string and environment overrides before engine creation."""
    try:
        parsed = urlsplit(url)
        hostname = (parsed.hostname or "").rstrip(".").lower()
        if parsed.scheme not in {"postgres", "postgresql", "postgresql+psycopg", "postgresql+psycopg2"}:
            raise ValueError
        if parsed.query or parsed.fragment:
            raise ValueError
        configured_overrides = [name for name in _POSTGRES_TARGET_ENV if name in os.environ]
        if configured_overrides:
            raise ValueError
        if not hostname or not parsed.path.strip("/") or parsed.port is not None and not 1 <= parsed.port <= 65535:
            raise ValueError
        if hostname != "localhost":
            address = ipaddress.ip_address(hostname)
            if not address.is_loopback:
                raise ValueError
        if parsed.username is not None:
            unquote(parsed.username)
        if parsed.password is not None:
            unquote(parsed.password)
    except (ValueError, UnicodeError) as exc:
        raise ValueError("DATABASE_URL must target a local PostgreSQL database on loopback.") from exc


def schema_ready(engine: Engine) -> bool:
    try:
        with engine.connect() as connection:
            # Executing these reads verifies both the contract and app-role grants.
            connection.execute(text("SELECT ticket_id, current_status FROM grp.tickets LIMIT 0"))
            return bool(connection.execute(text("SELECT grp.runtime_migration_ready()")).scalar_one())
    except Exception:
        return False
