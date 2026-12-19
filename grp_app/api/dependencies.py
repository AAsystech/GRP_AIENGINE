"""Session and role authorization dependencies for API routes."""

import base64
from fastapi import HTTPException, Request
from grp_app.auth.dev_employee import reauthorize_development_session
from grp_app.db.repositories.identity import session_principal
from grp_app.identity_contracts import session_digest


def request_session_digest(request: Request) -> bytes:
    token = request.cookies.get("grp_session", "")
    key = base64.b64decode(
        request.app.state.config.identity_session_hmac_key.get_secret_value(),
        altchars=b"-_",
        validate=True,
    )
    return session_digest(token, key)


async def current_citizen(connection, request: Request) -> dict:
    try:
        digest = request_session_digest(request)
    except (ValueError, UnicodeError):
        raise HTTPException(status_code=401, detail="Authentication required") from None
    principal = await session_principal(connection, digest)
    if (
        not principal
        or principal["type_code"] != "CITIZEN"
        or principal["authentication_method"] != "OTP"
    ):
        raise HTTPException(status_code=401, detail="Authentication required")
    return principal


async def current_employee(connection, request: Request) -> dict:
    try:
        digest = request_session_digest(request)
    except (ValueError, UnicodeError):
        raise HTTPException(status_code=401, detail="Authentication required") from None
    principal = await session_principal(connection, digest)
    if (
        not principal
        or principal["type_code"] != "GOVT_EMP"
        or principal["employment_status"] != "ACTIVE"
        or not principal["role_active"]
        or not principal["department_active"]
    ):
        raise HTTPException(status_code=401, detail="Authentication required")
    if principal["authentication_method"] == "DEV_EMPLOYEE":
        if not await reauthorize_development_session(request, connection, principal["user_id"]):
            raise HTTPException(status_code=401, detail="Authentication required")
    elif principal["authentication_method"] != "OTP":
        raise HTTPException(status_code=401, detail="Authentication required")
    return principal


async def current_identity(connection, request: Request) -> dict:
    try:
        principal = await session_principal(connection, request_session_digest(request))
    except (ValueError, UnicodeError):
        raise HTTPException(status_code=401, detail="Authentication required") from None
    if not principal:
        raise HTTPException(status_code=401, detail="Authentication required")
    if principal["type_code"] == "CITIZEN":
        return await current_citizen(connection, request)
    if principal["type_code"] == "GOVT_EMP":
        return await current_employee(connection, request)
    if (
        principal["type_code"] == "SYSTEM_USER"
        and principal["role_code"] == "SYSTEM_ADMIN"
        and principal["role_active"]
        and principal["authentication_method"] == "OTP"
    ):
        return principal
    raise HTTPException(status_code=401, detail="Authentication required")


def check_identity_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    permitted = {
        value.strip()
        for value in request.app.state.config.cors_allowed_origins.split(",")
        if value.strip()
    }
    if origin and origin not in permitted:
        raise HTTPException(status_code=403, detail="Request origin is not permitted")
