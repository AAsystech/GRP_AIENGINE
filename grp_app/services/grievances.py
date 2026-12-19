"""Grievance submission and attachment transaction coordination."""

from __future__ import annotations

import asyncio
from fastapi import HTTPException, Request, Response
import hashlib
import json
from grp_app.api.schemas import (
    GrievanceSubmitRequest as GrievanceSubmitRequest,
    GrievanceSubmissionResponse as GrievanceSubmissionResponse,
    AttachmentStoredResponse as AttachmentStoredResponse,
    AttachmentRequest as AttachmentRequest,
)
from grp_app.api.dependencies import current_citizen, current_employee, request_session_digest
from grp_app.db.repositories.identity import session_principal
from grp_app.db.repositories.tickets import (
    IdempotencyConflict,
    add_evidence,
    authorized_attachment,
    owns_ticket,
    register_submission,
)
from grp_app.storage.local import StorageError
from grp_app.storage.service import (
    AudioValidationUnavailable,
    InvalidRecording,
    save_audio,
    save_evidence,
)
from grp_app.api.dependencies import check_identity_origin
import logging

logger = logging.getLogger("uvicorn.error")


async def submit_grievance(payload: GrievanceSubmitRequest, request: Request, response: Response):
    check_identity_origin(request)
    response.headers["Cache-Control"] = "no-store"
    if any(
        (
            payload.title,
            payload.incident_area_id,
            payload.location_source,
            payload.ai_draft_id,
            payload.confirmed_summary,
        )
    ):
        raise HTTPException(status_code=422, detail="Unsupported submission fields")
    normalized = payload.model_dump(mode="json")
    digest = hashlib.sha256(
        json.dumps(normalized, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode(
            "utf-8"
        )
    ).digest()
    audio = None
    evidence = None
    database_write_finished = False
    try:
        if payload.input_mode == "VOICE" or payload.attachment is not None:
            # Authorize both before expensive media validation and before the write.
            async with request.app.state.db_pool.connection() as connection:
                await current_citizen(connection, request)
            async with request.app.state.audio_validation:
                if payload.input_mode == "VOICE":
                    audio = await asyncio.to_thread(
                        save_audio,
                        request.app.state.file_storage,
                        payload.audio_base64,
                        payload.audio_format,
                    )
                if payload.attachment is not None:
                    evidence = await asyncio.to_thread(
                        save_evidence,
                        request.app.state.file_storage,
                        payload.attachment.content_base64,
                        payload.attachment.content_type,
                    )
        async with request.app.state.db_pool.connection() as connection:
            async with connection.transaction():
                principal = await current_citizen(connection, request)
                row = await register_submission(
                    connection,
                    user_id=principal["user_id"],
                    idempotency_key=payload.idempotency_key,
                    request_digest=digest,
                    description=payload.description,
                    language=payload.language,
                    source_channel=payload.source_channel,
                    input_mode=payload.input_mode,
                    audio=audio,
                    evidence=evidence,
                    external_ai_consent=payload.external_ai_consent,
                )
                database_write_finished = True
        if not row.created:
            await discard_new_files(request, audio, evidence)
        return {
            "ticket_id": row.ticket_id,
            "ticket_number": row.ticket_number,
            "created": row.created,
            "status": row.status,
            "routing_state": row.routing_state,
            "attachment_stored": evidence is not None,
        }
    except InvalidRecording:
        await discard_new_files(request, audio, evidence)
        raise HTTPException(status_code=422, detail="Invalid recording or attachment") from None
    except (AudioValidationUnavailable, StorageError):
        await discard_new_files(request, audio, evidence)
        raise HTTPException(
            status_code=503, detail="File validation or storage is unavailable"
        ) from None
    except IdempotencyConflict:
        await discard_new_files(request, audio, evidence)
        raise HTTPException(
            status_code=409, detail="Submission key conflicts with another request"
        ) from None
    except HTTPException:
        await discard_new_files(request, audio, evidence)
        raise
    except Exception:
        # Before transaction-body completion no COMMIT has been attempted.
        # A failure during COMMIT is ambiguous, so retain files for reconciliation.
        if not database_write_finished:
            await discard_new_files(request, audio, evidence)
        logger.warning("grievance operation=submit category=database_unavailable")
        raise HTTPException(status_code=503, detail="Unable to submit grievance") from None


async def discard_new_files(request: Request, *files):
    for stored in files:
        if stored is not None:
            try:
                await asyncio.to_thread(request.app.state.file_storage.discard_unreferenced, stored)
            except StorageError:
                logger.warning(
                    "grievance operation=unused_file_cleanup category=storage_unavailable"
                )


async def add_grievance_attachment(
    ticket_id: int, payload: AttachmentRequest, request: Request, response: Response
):
    check_identity_origin(request)
    response.headers["Cache-Control"] = "no-store"
    stored = None
    database_write_finished = False
    try:
        async with request.app.state.db_pool.connection() as connection:
            principal = await current_citizen(connection, request)
            if not await owns_ticket(connection, principal["user_id"], ticket_id):
                raise HTTPException(status_code=404, detail="Grievance attachment is unavailable")
        async with request.app.state.audio_validation:
            stored = await asyncio.to_thread(
                save_evidence,
                request.app.state.file_storage,
                payload.content_base64,
                payload.content_type,
            )
        async with request.app.state.db_pool.connection() as connection:
            async with connection.transaction():
                principal = await current_citizen(connection, request)
                if not await owns_ticket(connection, principal["user_id"], ticket_id, lock=True):
                    raise HTTPException(
                        status_code=404, detail="Grievance attachment is unavailable"
                    )
                attachment_id = await add_evidence(
                    connection, principal["user_id"], ticket_id, stored
                )
                database_write_finished = True
        return {"status": "stored", "attachment_id": attachment_id}
    except HTTPException:
        await discard_new_files(request, stored)
        raise
    except InvalidRecording:
        raise HTTPException(status_code=422, detail="Invalid grievance attachment") from None
    except (AudioValidationUnavailable, StorageError):
        raise HTTPException(
            status_code=503, detail="File validation or storage is unavailable"
        ) from None
    except Exception:
        if not database_write_finished:
            await discard_new_files(request, stored)
        raise HTTPException(status_code=503, detail="Unable to save this attachment") from None


async def get_grievance_attachment(ticket_id: int, attachment_id: int, request: Request):
    try:
        digest = request_session_digest(request)
        async with request.app.state.db_pool.connection() as connection:
            principal = await session_principal(connection, digest)
            if not principal or principal["type_code"] not in {"CITIZEN", "GOVT_EMP"}:
                raise HTTPException(status_code=401, detail="Authentication required")
            if principal["type_code"] == "GOVT_EMP":
                principal = await current_employee(connection, request)
            elif principal["authentication_method"] != "OTP":
                raise HTTPException(status_code=401, detail="Authentication required")
            item = await authorized_attachment(
                connection, principal["user_id"], principal["type_code"], ticket_id, attachment_id
            )
        if not item:
            raise HTTPException(status_code=404, detail="Attachment not found")
        if item["file_type"] not in {
            "audio/webm",
            "audio/mp4",
            "audio/wav",
            "audio/mpeg",
            "image/jpeg",
            "image/png",
            "application/pdf",
        }:
            raise StorageError("Invalid stored file type")
        content = await asyncio.to_thread(request.app.state.file_storage.read, item["file_url"])
        return Response(
            content=content,
            media_type=item["file_type"],
            headers={
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Content-Disposition": f'attachment; filename="{item["file_url"].split("/")[-1]}"',
            },
        )
    except (ValueError, UnicodeError):
        raise HTTPException(status_code=401, detail="Authentication required") from None
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=503, detail="Attachment is unavailable") from None
