"""API request and response schemas and media validation."""

import base64
import hashlib
import uuid
from datetime import datetime
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from grp_app.identity_contracts import RegistrationRequest, normalize_email, normalize_mobile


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


class ChallengeResponse(BaseModel):
    challenge_id: uuid.UUID


class LoginChallengeResponse(BaseModel):
    challenge_id: uuid.UUID | None = None
    status: Literal["authenticated"] | None = None
    landing: Literal["officer"] | None = None


class LoginResponse(BaseModel):
    status: Literal["authenticated"]
    landing: Literal["citizen", "officer", "administrator"]


class RegistrationResponse(BaseModel):
    status: Literal["registered"]
    next_step: Literal["sign_in"]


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


class StaffVerificationRequest(BaseModel):
    contact: str = Field(min_length=3, max_length=320)


class StaffVerificationCompleteRequest(BaseModel):
    challenge_id: uuid.UUID
    contact: str = Field(min_length=3, max_length=320)
    otp: str = Field(min_length=4, max_length=9, repr=False)


class StaffProvisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    mobile: str
    official_email: str
    employee_number: str = Field(min_length=1, max_length=100)
    designation_role_id: int = Field(gt=0)
    department_id: int = Field(gt=0)
    application_role: Literal["OFFICER", "SUPERVISOR"]
    jurisdiction_area_ids: list[int] = Field(min_length=1, max_length=20)

    @field_validator("mobile")
    @classmethod
    def mobile_format(cls, value: str) -> str:
        return normalize_mobile(value)

    @field_validator("official_email")
    @classmethod
    def email_format(cls, value: str) -> str:
        return normalize_email(value)

    @field_validator("jurisdiction_area_ids")
    @classmethod
    def unique_jurisdictions(cls, value: list[int]) -> list[int]:
        if any(area_id < 1 for area_id in value) or len(value) != len(set(value)):
            raise ValueError("Invalid jurisdiction")
        return value


class AdminStaffOption(BaseModel):
    option_type: Literal["DEPARTMENT", "DESIGNATION"]
    option_id: int
    label: str


class AdminStaffOptions(BaseModel):
    departments: list[AdminStaffOption]
    designations: list[AdminStaffOption]


class GrievanceAttachmentUpload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_name: str = Field(min_length=1, max_length=255)
    content_type: Literal["image/jpeg", "image/png", "application/pdf"]
    content_base64: str = Field(min_length=8, max_length=13_400_000, repr=False)

    @field_validator("file_name")
    @classmethod
    def safe_filename(cls, value: str) -> str:
        if (
            value in {".", ".."}
            or any(ch in value for ch in "/\\:")
            or any(ord(ch) < 32 for ch in value)
        ):
            raise ValueError("Invalid filename")
        return value


class GrievanceSubmitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    idempotency_key: uuid.UUID
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, min_length=1, max_length=10000)
    audio_base64: str | None = Field(default=None, min_length=8, max_length=13_400_000, repr=False)
    audio_format: Literal["webm", "m4a", "mp4", "wav", "mp3"] | None = None
    language: Literal["en", "te"]
    incident_area_id: int | None = Field(default=None, gt=0)
    location_source: (
        Literal["CITIZEN_TEXT_CONFIRMATION", "CITIZEN_SELECTED", "UNRESOLVED"] | None
    ) = None
    input_mode: Literal["TEXT", "VOICE"] = "TEXT"
    ai_draft_id: uuid.UUID | None = None
    confirmed_summary: str | None = Field(default=None, max_length=2000)
    external_ai_consent: bool = Field(default=False, strict=True)
    source_channel: Literal["WEB", "MOBILE"]
    attachment: GrievanceAttachmentUpload | None = None

    @model_validator(mode="after")
    def require_one_input(self):
        if self.input_mode == "TEXT" and (
            not self.description or self.audio_base64 is not None or self.audio_format is not None
        ):
            raise ValueError("Text input must contain only a description")
        if self.input_mode == "VOICE" and (
            self.description is not None or self.audio_base64 is None or self.audio_format is None
        ):
            raise ValueError("Voice input must contain a recording")
        return self


class GrievanceRecord(BaseModel):
    ticket_id: int
    ticket_number: str
    title: str | None
    current_status: str
    created_at: datetime
    description: str | None
    language_code: str
    priority: str | None = None
    incident_area_id: int | None
    area_label: str | None
    summary: str | None = None
    department_name: str | None = None
    officer_name: str | None = None
    officer_designation: str | None = None
    officer_public_email: str | None = None
    routing_state: str | None = None
    routing_reason: str | None = None
    status_history: list[dict[str, object]] = Field(default_factory=list)
    processing_status: str | None = None


class GrievanceSubmissionResponse(BaseModel):
    ticket_id: int
    ticket_number: str
    created: bool
    status: str | None
    routing_state: str | None
    attachment_stored: bool


class AttachmentStoredResponse(BaseModel):
    status: Literal["stored"]
    attachment_id: int


class LocationSearchResult(BaseModel):
    area_id: int
    country_id: int
    parent_area_id: int | None
    area_kind: str
    label: str
    parent_path: str
    official_code: str | None


class AttachmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_name: str = Field(min_length=1, max_length=255)
    content_type: Literal["image/jpeg", "image/png", "application/pdf"]
    content_base64: str = Field(min_length=8, max_length=13_400_000, repr=False)

    @field_validator("file_name")
    @classmethod
    def safe_filename(cls, value: str) -> str:
        return GrievanceAttachmentUpload.safe_filename(value)


def _decode_attachment(
    payload: GrievanceAttachmentUpload | AttachmentRequest,
) -> tuple[bytes, bytes]:
    try:
        content = base64.b64decode(payload.content_base64, validate=True)
    except (ValueError, base64.binascii.Error):
        raise HTTPException(status_code=422, detail="Invalid attachment") from None
    if not content or len(content) > 10_000_000:
        raise HTTPException(status_code=413, detail="Attachment is too large")
    valid_signature = {
        "application/pdf": content.startswith(b"%PDF-"),
        "image/png": content.startswith(b"\x89PNG\r\n\x1a\n"),
        "image/jpeg": content.startswith(b"\xff\xd8\xff"),
    }[payload.content_type]
    if not valid_signature:
        raise HTTPException(status_code=422, detail="Attachment type does not match its content")
    return content, hashlib.sha256(content).digest()


def _decode_voice_input(payload: GrievanceSubmitRequest) -> tuple[bytes, str] | None:
    if payload.audio_base64 is None:
        return None
    try:
        content = base64.b64decode(payload.audio_base64, validate=True)
    except (ValueError, base64.binascii.Error):
        raise HTTPException(status_code=422, detail="Invalid recording") from None
    if not content or len(content) > 10_000_000:
        raise HTTPException(status_code=413, detail="Recording is too large")
    content_type = {
        "webm": "audio/webm",
        "m4a": "audio/mp4",
        "mp4": "audio/mp4",
        "wav": "audio/wav",
        "mp3": "audio/mpeg",
    }[payload.audio_format]
    return content, content_type


class ApplicationAccess(BaseModel):
    roles: list[str]
    permissions: list[str]


class StaffQueueItem(BaseModel):
    ticket_id: int
    ticket_number: str
    title: str | None
    current_status: str
    priority: str | None
    created_at: datetime


class StaffDashboard(BaseModel):
    first_name: str | None
    last_name: str | None
    preferred_language: Literal["en", "te"] | None
    designation: str
    department_names: list[str]
    roles: list[str]
    permissions: list[str]
    availability_status: Literal["AVAILABLE", "UNAVAILABLE", "UNKNOWN"] | None
    work_queue: list[StaffQueueItem]


class StaffAvailabilityRequest(BaseModel):
    status: Literal["AVAILABLE", "UNAVAILABLE"]


class StaffPlanAction(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    description: str = Field(min_length=1, max_length=500)
    evidence_to_collect: list[str] = Field(default_factory=list, max_length=5)


class StaffPlanReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    decision: Literal["APPROVE", "REJECT", "MODIFY"]
    note: str | None = Field(default=None, max_length=2000)
    actions: list[StaffPlanAction] | None = Field(default=None, min_length=1, max_length=8)


class StaffCommentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    comment_text: str = Field(min_length=1, max_length=2000)
    visibility: Literal["PUBLIC", "INTERNAL"] = "PUBLIC"


class LanguageUpdate(BaseModel):
    language: Literal["en", "te"]
