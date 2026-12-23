"""Strict local-only development access for provisioned government employees."""

import base64
import hmac
import ipaddress
import os

from grp_app.auth.login import InvalidLogin, normalize_contact
from grp_app.db.repositories import challenges, identity
from grp_app.identity_contracts import new_session_token, session_digest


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
    binding_key = base64.b64decode(
        config.identity_binding_hmac_key.get_secret_value(), altchars=b"-_", validate=True
    )
    session_key = base64.b64decode(
        config.identity_session_hmac_key.get_secret_value(), altchars=b"-_", validate=True
    )

    def digest(scope: str, value: str) -> bytes:
        return hmac.digest(
            binding_key, scope.encode("ascii") + b"\0" + value.encode("utf-8"), "sha256"
        )

    async with request.app.state.db_pool.connection() as conn:
        async with conn.transaction():
            await challenges.reserve_issue(
                conn, digest("contact", email), digest("ip", request.client.host)
            )
            employee = await identity.development_employee_by_email(conn, email)
            if employee is None:
                return None
            token = new_session_token()
            await identity.issue_development_session(
                conn, employee["user_id"], session_digest(token, session_key)
            )
            return token


async def reauthorize_development_session(request, conn, user_id: int) -> bool:
    if not local_request_allowed(request, request.app.state.config):
        return False
    return await identity.development_employee_by_id(conn, user_id) is not None
