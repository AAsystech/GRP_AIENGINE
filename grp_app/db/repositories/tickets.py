"""Durable, user-scoped ticket registration against the GRP_DB schema."""

from dataclasses import dataclass
from uuid import UUID, uuid4

from psycopg import AsyncConnection
from psycopg.types.json import Jsonb

from grp_app.storage.local import StoredFile


class IdempotencyConflict(Exception):
    """The key was already used with different submission content."""


@dataclass(frozen=True)
class Registration:
    ticket_id: int
    ticket_number: str
    created: bool
    status: str | None
    routing_state: str | None


async def register_text(
    conn: AsyncConnection,
    *,
    user_id: int,
    idempotency_key: UUID,
    request_digest: bytes,
    description: str,
    language: str,
    source_channel: str,
) -> Registration:
    """Register a text submission in the caller's transaction.

    The caller must authenticate and authorize the user, validate and hash the
    complete request, and commit the transaction only after this returns.
    """
    return await register_submission(
        conn,
        user_id=user_id,
        idempotency_key=idempotency_key,
        request_digest=request_digest,
        description=description,
        language=language,
        source_channel=source_channel,
        input_mode="TEXT",
        audio=None,
        evidence=None,
    )


async def register_submission(
    conn: AsyncConnection,
    *,
    user_id: int,
    idempotency_key: UUID,
    request_digest: bytes,
    description: str | None,
    language: str,
    source_channel: str,
    input_mode: str,
    audio: StoredFile | None,
    evidence: StoredFile | None,
    external_ai_consent: bool = False,
) -> Registration:
    if input_mode == "TEXT":
        if (
            not description
            or not description.strip()
            or len(description) > 10000
            or audio is not None
        ):
            raise ValueError("Invalid description")
    elif input_mode != "VOICE" or description is not None or audio is None:
        raise ValueError("Invalid recording")
    if len(request_digest) != 32 or language not in {"en", "te"}:
        raise ValueError("Invalid submission metadata")
    if source_channel not in {"WEB", "MOBILE"}:
        raise ValueError("Invalid source channel")
    number = f"FZ-{uuid4().hex.upper()}"
    cur = await conn.execute(
        """INSERT INTO grp.tickets
           (ticket_number, created_by_user_id, description, raw_text, input_mode,
            input_language, source_channel, idempotency_key, request_digest,
            routing_status, routing_reason, current_status, created_at, updated_at)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s,
                   'PENDING', 'Awaiting authorized processing', 'OPEN', now(), now())
           ON CONFLICT (created_by_user_id, idempotency_key) DO NOTHING
           RETURNING ticket_id, ticket_number, current_status, routing_status""",
        (
            number,
            user_id,
            description,
            description,
            input_mode,
            language,
            source_channel,
            idempotency_key,
            request_digest,
        ),
    )
    row = await cur.fetchone()
    if row is None:
        cur = await conn.execute(
            """SELECT ticket_id, ticket_number, request_digest, current_status, routing_status FROM grp.tickets
               WHERE created_by_user_id = %s AND idempotency_key = %s""",
            (user_id, idempotency_key),
        )
        existing = await cur.fetchone()
        if existing is None or bytes(existing["request_digest"] or b"") != request_digest:
            raise IdempotencyConflict
        return Registration(
            existing["ticket_id"],
            existing["ticket_number"],
            False,
            existing["current_status"],
            existing["routing_status"],
        )

    ticket_id = row["ticket_id"]
    for stored in (audio, evidence):
        if stored is None:
            continue
        await conn.execute(
            """INSERT INTO grp.ticket_attachments
               (ticket_id, file_name, file_type, file_size, file_url, attachment_type,
                uploaded_by_user_id, visibility, created_at)
               VALUES (%s, %s, %s, %s, %s, %s, %s, 'CITIZEN', now())""",
            (
                ticket_id,
                stored.name,
                stored.content_type,
                stored.size,
                stored.key,
                stored.attachment_type,
                user_id,
            ),
        )
    await conn.execute(
        """INSERT INTO grp.ticket_activity
           (ticket_id, activity_type, performed_by_user_id, performed_by_type,
            description, new_status, visibility, created_at)
           VALUES (%s, 'REGISTERED', %s, 'CITIZEN', 'Grievance registered',
                   'OPEN', 'CITIZEN', now())""",
        (ticket_id, user_id),
    )
    run_id = uuid4()
    await conn.execute(
        """INSERT INTO grp.ai_runs
           (run_id, thread_id, ticket_id, initiated_by_user_id, workflow_name,
            trigger_type, status, attempt_count, input_data, created_at, updated_at)
           VALUES (%s, %s, %s, %s, 'grievance', 'SUBMISSION', 'PENDING', 0, %s, now(), now())""",
        (
            run_id,
            str(run_id),
            ticket_id,
            user_id,
            Jsonb({"external_ai_consent": external_ai_consent is True}),
        ),
    )
    return Registration(
        ticket_id, row["ticket_number"], True, row["current_status"], row["routing_status"]
    )


async def list_owned_tickets(
    conn: AsyncConnection, user_id: int, ticket_id: int | None = None
) -> list[dict]:
    """Return only citizen-visible persisted information for one account."""
    cur = await conn.execute(
        """SELECT t.ticket_id, t.ticket_number, t.title, t.description, t.raw_text,
                  t.current_status, t.created_at, t.input_language AS language_code,
                  t.priority, t.org_unit_id AS incident_area_id, g.org_name AS area_label,
                  t.department_id, d.department_name, t.routing_status AS routing_state,
                  CASE WHEN t.routing_reason IN ('LOCATION_UNRESOLVED','DEPARTMENT_UNRESOLVED',
                       'NO_ELIGIBLE_EMPLOYEE','Awaiting authorized processing')
                       THEN t.routing_reason ELSE NULL END AS routing_reason,
                  u.display_name AS officer_name, r.role_name AS officer_designation,
                  run.status AS processing_status
           FROM grp.tickets t
           LEFT JOIN grp.org_units g ON g.org_unit_id=t.org_unit_id
           LEFT JOIN grp.departments d ON d.department_id=t.department_id
           LEFT JOIN grp.ticket_assignments a ON a.ticket_id=t.ticket_id AND a.unassigned_at IS NULL
           LEFT JOIN grp.users u ON u.user_id=a.assigned_to_user_id
           LEFT JOIN grp.roles r ON r.role_id=a.role_id
           LEFT JOIN LATERAL (
               SELECT status FROM grp.ai_runs WHERE ticket_id=t.ticket_id AND workflow_name='grievance'
               ORDER BY created_at DESC, run_id DESC LIMIT 1
           ) run ON TRUE
           WHERE t.created_by_user_id=%s AND (%s::bigint IS NULL OR t.ticket_id=%s)
           ORDER BY t.created_at DESC, t.ticket_id DESC LIMIT 100""",
        (user_id, ticket_id, ticket_id),
    )
    rows = list(await cur.fetchall())
    for row in rows:
        cur = await conn.execute(
            """SELECT coalesce(new_status,activity_type) AS status, created_at AS changed_at,
                      description
               FROM grp.ticket_activity
               WHERE ticket_id=%s AND visibility='CITIZEN'
               ORDER BY created_at, activity_id LIMIT 100""",
            (row["ticket_id"],),
        )
        row["status_history"] = list(await cur.fetchall())
        row["summary"] = row["description"] if row["title"] else None
        row["description"] = row["raw_text"] or row["description"]
        del row["raw_text"]
    return rows


async def authorized_attachment(
    conn: AsyncConnection, user_id: int, user_type: str, ticket_id: int, attachment_id: int
) -> dict | None:
    cur = await conn.execute(
        """SELECT f.file_name, f.file_type, f.file_url FROM grp.ticket_attachments f
           JOIN grp.tickets t ON t.ticket_id=f.ticket_id
           WHERE f.ticket_id=%s AND f.attachment_id=%s AND f.visibility='CITIZEN'
             AND ((%s='CITIZEN' AND t.created_by_user_id=%s)
                  OR (%s='GOVT_EMP' AND EXISTS (
                    SELECT 1 FROM grp.ticket_assignments a WHERE a.ticket_id=t.ticket_id
                      AND a.assigned_to_user_id=%s AND a.unassigned_at IS NULL)))""",
        (ticket_id, attachment_id, user_type, user_id, user_type, user_id),
    )
    return await cur.fetchone()


async def owns_ticket(
    conn: AsyncConnection, user_id: int, ticket_id: int, *, lock: bool = False
) -> bool:
    query = "SELECT ticket_id FROM grp.tickets WHERE ticket_id=%s AND created_by_user_id=%s"
    if lock:
        query += " FOR UPDATE"
    cursor = await conn.execute(query, (ticket_id, user_id))
    return await cursor.fetchone() is not None


async def add_evidence(
    conn: AsyncConnection, user_id: int, ticket_id: int, stored: StoredFile
) -> int:
    cursor = await conn.execute(
        """INSERT INTO grp.ticket_attachments
           (ticket_id, file_name, file_type, file_size, file_url, attachment_type,
            uploaded_by_user_id, visibility, created_at)
           VALUES (%s, %s, %s, %s, %s, 'EVIDENCE', %s, 'CITIZEN', now())
           RETURNING attachment_id""",
        (ticket_id, stored.name, stored.content_type, stored.size, stored.key, user_id),
    )
    attachment_id = (await cursor.fetchone())["attachment_id"]
    await conn.execute(
        """INSERT INTO grp.ticket_activity
           (ticket_id, activity_type, performed_by_user_id, performed_by_type,
            description, visibility, created_at)
           VALUES (%s, 'ATTACHMENT_ADDED', %s, 'CITIZEN', 'Attachment added', 'CITIZEN', now())""",
        (ticket_id, user_id),
    )
    return attachment_id
