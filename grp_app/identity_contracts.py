"""Identity primitives and contracts, not an authentication endpoint or session store."""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, field_validator


def normalize_mobile(value: str) -> str:
    # Require an explicit international country code; no guessing from geography.
    value = re.sub(r"[ ()-]", "", value.strip())
    if not (re.fullmatch(r"\+91[0-9]{10}", value) or re.fullmatch(r"\+1[0-9]{10}", value)):
        raise ValueError("Use an India or US international mobile number")
    return value


def normalize_email(value: str) -> str:
    # Preserve local-part case. This deliberately accepts only a conservative ASCII subset.
    value = value.strip()
    if not value.isascii() or len(value) > 254 or value.count("@") != 1:
        raise ValueError("Invalid email address")
    local, domain = value.rsplit("@", 1)
    if (
        not re.fullmatch(r"[A-Za-z0-9!#$%&'*+/=?^_`{|}~.-]{1,64}", local)
        or local.startswith(".")
        or local.endswith(".")
        or ".." in local
        or len(domain) > 253
        or "." not in domain
    ):
        raise ValueError("Invalid email address")
    labels = domain.split(".")
    if any(
        not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", part) for part in labels
    ):
        raise ValueError("Invalid email address")
    return f"{local}@{domain.lower()}"


class RegistrationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    mobile: str
    email: str | None = None
    country_id: int = Field(gt=0)
    state_area_id: int = Field(gt=0)
    district_area_id: int = Field(gt=0)
    sub_district_area_id: int = Field(gt=0)
    local_body_area_id: int = Field(gt=0)
    city_area_id: int | None = Field(default=None, gt=0)
    address_line1: str = Field(min_length=1, max_length=255)
    address_line2: str | None = Field(default=None, max_length=255)
    postal_code: str = Field(min_length=1, max_length=20)
    language: Literal["en", "te"] = "en"

    @field_validator("mobile")
    @classmethod
    def mobile_format(cls, value: str) -> str:
        return normalize_mobile(value)

    @field_validator("email")
    @classmethod
    def email_format(cls, value: str | None) -> str | None:
        return normalize_email(value) if value else None


class RegistrationResult(BaseModel):
    status: Literal["registered"] = "registered"
    next_step: Literal["sign_in"] = "sign_in"


class ProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    address_line1: str = Field(min_length=1, max_length=255)
    address_line2: str | None = Field(default=None, max_length=255)
    postal_code: str = Field(min_length=1, max_length=20)
    language: Literal["en", "te"]


class IdentityService(Protocol):
    async def begin_registration(self, request: RegistrationRequest) -> str: ...
    async def complete_registration(
        self, challenge_id: str, request: RegistrationRequest, otp: str
    ) -> RegistrationResult: ...
    async def begin_login(self, contact: str) -> str: ...
    async def finish_login(self, challenge_id: str, otp: str) -> str: ...
    async def revoke_session(self, token: str) -> None: ...


def challenge_binding(
    key: bytes,
    *,
    purpose: str,
    contact: str,
    challenge_id: str,
    request: RegistrationRequest | None = None,
) -> bytes:
    if (
        len(key) < 32
        or purpose
        not in {"REGISTER", "LOGIN", "LINK", "CHANGE", "STEP_UP", "STAFF_VERIFY", "CITIZEN_VERIFY"}
        or not contact
        or not challenge_id
    ):
        raise ValueError("Invalid challenge binding inputs")
    if (purpose == "REGISTER") != (request is not None):
        raise ValueError("Registration challenges must bind a registration payload")
    if request is not None and contact != request.mobile:
        raise ValueError("Registration challenge must bind the submitted mobile number")
    payload = {
        "purpose": purpose,
        "contact": contact,
        "challenge_id": challenge_id,
        "registration": request.model_dump(mode="json") if request else None,
    }
    canonical = json.dumps(
        payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    ).encode("utf-8")
    return hmac.digest(key, b"grp-challenge-v1\0" + canonical, "sha256")


def verify_binding(expected: bytes, actual: bytes) -> bool:
    return hmac.compare_digest(expected, actual)


def new_session_token() -> str:
    return secrets.token_urlsafe(32)


def session_digest(token: str, key: bytes) -> bytes:
    if len(key) < 32 or len(token) < 40 or len(token) > 128:
        raise ValueError("Invalid session digest inputs")
    return hmac.digest(key, b"grp-session-v1\0" + token.encode("utf-8"), hashlib.sha256)
