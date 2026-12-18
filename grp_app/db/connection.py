"""Managed asynchronous connections to the designated local application database."""

import os
from urllib.parse import urlsplit

from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool


def validate_database_url(url: str) -> str:
    """Reject hosted, legacy, privileged, and connection-option targets."""
    # Existing local configurations may use SQLAlchemy's Psycopg URI spelling.
    # Normalize the scheme without touching credentials or the target.
    if url.startswith("postgresql+psycopg://"):
        url = "postgresql://" + url[len("postgresql+psycopg://") :]
    parsed = urlsplit(url)
    try:
        valid = (
            parsed.scheme in {"postgres", "postgresql"}
            and parsed.hostname in {"127.0.0.1", "localhost", "::1"}
            and parsed.port == 55435
            and parsed.path == "/grp_dev"
            and parsed.username == "grp_app"
            and not parsed.query
            and not parsed.fragment
            and not any(
                name in os.environ
                for name in (
                    "PGHOST",
                    "PGHOSTADDR",
                    "PGPORT",
                    "PGDATABASE",
                    "PGUSER",
                    "PGSERVICE",
                    "PGSERVICEFILE",
                    "PGSYSCONFDIR",
                    "PGOPTIONS",
                    "PGLOADBALANCEHOSTS",
                    "PGTARGETSESSIONATTRS",
                )
            )
        )
    except ValueError:
        valid = False
    if not valid:
        raise ValueError("DATABASE_URL must target the designated local grp_app database")
    return url


def create_pool(url: str) -> AsyncConnectionPool:
    return AsyncConnectionPool(
        conninfo=validate_database_url(url),
        min_size=1,
        max_size=5,
        open=False,
        kwargs={"row_factory": dict_row, "connect_timeout": 3},
    )


async def check_schema(pool: AsyncConnectionPool) -> None:
    """Check runtime access to core application and framework tables without DDL."""
    async with pool.connection() as connection:
        await connection.execute("SELECT ticket_id, created_by_user_id FROM grp.tickets LIMIT 0")
        await connection.execute("SELECT run_id, lease_token FROM grp.ai_runs LIMIT 0")
        await connection.execute("SELECT session_id, token_digest FROM grp.auth_sessions LIMIT 0")
        await connection.execute("SELECT thread_id FROM langgraph.checkpoints LIMIT 0")
