"""Strict local-only access to the explicitly approved seeded directory."""

import csv
import asyncio
import hashlib
import ipaddress
import os
from pathlib import Path

from grp_app.auth.login import InvalidLogin, LoginService, normalize_contact
from grp_app.db.repositories import challenges, identity
from grp_app.identity_contracts import new_session_token, session_digest


# Fingerprint of the owner-approved GRP_DB seed, normalized to LF. A changed
# directory requires explicit review before it can authorize bypass sessions.
APPROVED_SEED_SHA256 = "a355308dd9dcae5dcb427d013bc748ac149f49de68dd7b0f9a4d38d73ffcc492"
SEED_PATH = Path(__file__).resolve().parents[3] / "GRP_DB" / "seed" / "seed.sql"


def local_request_allowed(request, config) -> bool:
    if not config.dev_employee_auto_login or config.app_env != "development":
        return False
    if any(
        name in os.environ
        for name in (
            "CI",
            "KUBERNETES_SERVICE_HOST",
            "AWS_EXECUTION_ENV",
            "WEBSITE_INSTANCE_ID",
            "DYNO",
        )
    ):
        return False
    if any(
        name.startswith("x-forwarded-") or name in {"forwarded", "x-real-ip", "via"}
        for name in request.headers
    ):
        return False
    try:
        peer = ipaddress.ip_address(request.client.host if request.client else "")
        server = ipaddress.ip_address(request.scope.get("server", ("", 0))[0])
        return peer.is_loopback and server.is_loopback
    except (ValueError, TypeError, IndexError):
        return False


def approved_seed_directory() -> dict[str, tuple[int, int, int, int]]:
    """Read the pinned seed in place; never write or expose directory contents."""
    try:
        data = SEED_PATH.read_bytes().replace(b"\r\n", b"\n")
        if hashlib.sha256(data).hexdigest() != APPROVED_SEED_SHA256:
            return {}
        text = data.decode("utf-8")
        section = text.split("INSERT INTO grp.users ", 1)[1].split("VALUES", 1)[1].split(";", 1)[0]
        result = {}
        for line in section.strip().splitlines():
            row_text = line.strip().removesuffix(",")
            if not (row_text.startswith("(") and row_text.endswith(")")):
                return {}
            row = next(csv.reader([row_text[1:-1]], quotechar="'", skipinitialspace=True))
            if (
                len(row) != 17
                or row[1] != "2"
                or row[9:14] != ["ACTIVE", "AVAILABLE", "true", "true", "ADMIN_PROVISIONED"]
            ):
                return {}
            email = row[7].strip().casefold()
            if not email or email in result:
                return {}
            result[email] = (int(row[0]), int(row[2]), int(row[3]), int(row[16]))
        return result if len(result) == 126 else {}
    except (OSError, UnicodeError, ValueError, IndexError, csv.Error):
        return {}


async def try_development_login(request, raw_contact: str) -> str | None:
    config = request.app.state.config
    if not local_request_allowed(request, config):
        return None
    try:
        email = normalize_contact(raw_contact)
    except InvalidLogin:
        return None
    if email.startswith("+"):
        return None
    directory = await asyncio.to_thread(approved_seed_directory)
    seed = directory.get(email)
    if seed is None:
        return None
    service = LoginService(request.app.state.db_pool, request.app.state.otp_provider, config)
    async with request.app.state.db_pool.connection() as conn:
        async with conn.transaction():
            await challenges.reserve_issue(
                conn, service._digest("contact", email), service._digest("ip", request.client.host)
            )
            if not await identity.seed_employee_matches(conn, email, seed):
                return None
            token = new_session_token()
            await identity.issue_development_session(
                conn, seed[0], session_digest(token, service.session_key)
            )
            return token


async def reauthorize_development_session(request, conn, user_id: int) -> bool:
    if not local_request_allowed(request, request.app.state.config):
        return False
    email = await challenges.current_email(conn, user_id)
    if not email:
        return False
    try:
        email = normalize_contact(email)
    except InvalidLogin:
        return False
    directory = await asyncio.to_thread(approved_seed_directory)
    seed = directory.get(email)
    return bool(
        seed and seed[0] == user_id and await identity.seed_employee_matches(conn, email, seed)
    )
