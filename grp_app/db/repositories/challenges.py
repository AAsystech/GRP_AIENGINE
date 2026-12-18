"""Persistent identity challenges and bounded, serialized issuance limits."""

from uuid import UUID, uuid4

from psycopg import AsyncConnection


class RateLimited(Exception):
    pass


async def reserve_issue(
    conn: AsyncConnection, contact_digest: bytes, ip_digest: bytes
) -> list[UUID]:
    # A shared global lock serializes the rolling-window checks with inserts.
    await conn.execute("SELECT pg_advisory_xact_lock(hashtextextended('grp-identity-rate-v1', 0))")
    for purpose, digest, limit in (
        ("RATE_CONTACT", contact_digest, 5),
        ("RATE_IP", ip_digest, 30),
        ("RATE_GLOBAL", b"global", 300),
    ):
        cur = await conn.execute(
            """SELECT count(*) AS count FROM grp.auth_challenges
               WHERE purpose=%s AND contact_digest=%s AND created_at > now()-interval '15 minutes'""",
            (purpose, digest),
        )
        if (await cur.fetchone())["count"] >= limit:
            raise RateLimited
    created = []
    for purpose, digest in (
        ("RATE_CONTACT", contact_digest),
        ("RATE_IP", ip_digest),
        ("RATE_GLOBAL", b"global"),
    ):
        marker_id = uuid4()
        await conn.execute(
            """INSERT INTO grp.auth_challenges
               (challenge_id, purpose, contact_digest, status, attempt_count, created_at, expires_at)
               VALUES (%s, %s, %s, 'RATE', 0, now(), now()+interval '15 minutes')""",
            (marker_id, purpose, digest),
        )
        created.append(marker_id)
    return created


async def lookup_login(
    conn: AsyncConnection, contact: str, *, contact_digest: bytes, lock: bool = False
) -> dict | None:
    if contact.startswith("+"):
        clause = "t.type_code='CITIZEN' AND regexp_replace(u.phone, '[^0-9]', '', 'g')=%s"
        value = contact[1:]
    else:
        # Include every account type in the ambiguity check.
        clause = "lower(btrim(u.email))=lower(%s)"
        value = contact
    query = f"""SELECT u.user_id, u.is_active, u.is_verified, u.employment_status,
                       t.type_code, t.is_active AS type_active, r.role_code,
                       r.is_active AS role_active, d.is_active AS department_active
                FROM grp.users u JOIN grp.user_type t ON t.user_type_id=u.user_type_id
                LEFT JOIN grp.roles r ON r.role_id=u.role_id
                LEFT JOIN grp.departments d ON d.department_id=u.department_id
                WHERE {clause} LIMIT 2"""
    if lock:
        query += " FOR UPDATE OF u"
    cur = await conn.execute(query, (value,))
    rows = await cur.fetchall()
    if len(rows) != 1:
        return None
    row = rows[0]
    if not row["is_active"] or not row["is_verified"] or not row["type_active"]:
        return None
    if row["type_code"] == "CITIZEN" and contact.startswith("+"):
        return row
    if row["type_code"] == "CITIZEN" and not contact.startswith("+"):
        if await verified_email_exists(conn, row["user_id"], contact_digest):
            return row
    if row["type_code"] == "GOVT_EMP" and not contact.startswith("+"):
        if row["employment_status"] == "ACTIVE" and row["role_active"] and row["department_active"]:
            return row
    if row["type_code"] == "SYSTEM_USER" and not contact.startswith("+"):
        if row["role_code"] == "SYSTEM_ADMIN" and row["role_active"]:
            return row
    return None


async def create_challenge(
    conn: AsyncConnection,
    challenge_id: UUID,
    user_id: int | None,
    channel: str,
    contact_digest: bytes,
    binding_digest: bytes,
    purpose: str = "LOGIN",
    sendable: bool | None = None,
) -> None:
    if purpose not in {"LOGIN", "LINK", "REGISTER"}:
        raise ValueError("Invalid challenge purpose")
    if sendable is None:
        sendable = user_id is not None
    await conn.execute(
        """INSERT INTO grp.auth_challenges
           (challenge_id,user_id,purpose,channel,contact_digest,binding_digest,status,
            attempt_count,created_at,expires_at)
           VALUES (%s,%s,%s,%s,%s,%s,%s,0,now(),now()+interval '10 minutes')""",
        (
            challenge_id,
            user_id,
            purpose,
            channel,
            contact_digest,
            binding_digest,
            "SENDING" if sendable else "DUMMY",
        ),
    )


async def set_provider_reference(conn: AsyncConnection, challenge_id: UUID, protected: str) -> bool:
    cur = await conn.execute(
        """UPDATE grp.auth_challenges SET provider_reference=%s,status='PENDING'
           WHERE challenge_id=%s AND status='SENDING' AND expires_at>now() RETURNING challenge_id""",
        (protected, challenge_id),
    )
    return await cur.fetchone() is not None


async def claim_verification(
    conn: AsyncConnection, challenge_id: UUID, purpose: str = "LOGIN", user_id: int | None = None
) -> dict | None:
    cur = await conn.execute(
        """UPDATE grp.auth_challenges SET status='VERIFYING',attempt_count=attempt_count+1
           WHERE challenge_id=%s AND purpose=%s AND status='PENDING'
             AND (%s::bigint IS NULL OR user_id=%s)
             AND expires_at>now() AND attempt_count<5 AND provider_reference IS NOT NULL
           RETURNING user_id,contact_digest,binding_digest,provider_reference""",
        (challenge_id, purpose, user_id, user_id),
    )
    return await cur.fetchone()


async def release_verification(
    conn: AsyncConnection, challenge_id: UUID, *, uncertain: bool = False
) -> None:
    await conn.execute(
        """UPDATE grp.auth_challenges SET status=CASE WHEN %s THEN 'UNCERTAIN'
               WHEN attempt_count>=5 THEN 'EXHAUSTED' ELSE 'PENDING' END
           WHERE challenge_id=%s AND status='VERIFYING'""",
        (uncertain, challenge_id),
    )


async def audit_failed_verification(
    conn: AsyncConnection,
    challenge_id: UUID,
    user_id: int | None,
    action: str = "LOGIN_VERIFY_FAILED",
) -> None:
    await conn.execute(
        """INSERT INTO grp_audit.audit_events
           (actor_user_id,action,entity_type,entity_id,outcome,created_at)
           VALUES (%s,%s,'CHALLENGE',%s,'FAILURE',now())""",
        (user_id, action, str(challenge_id)),
    )


async def audit_invalid_input(conn: AsyncConnection, correlation: UUID) -> None:
    await conn.execute(
        """INSERT INTO grp_audit.audit_events (action,entity_type,entity_id,outcome,created_at)
           VALUES ('IDENTITY_INPUT_INVALID','CHALLENGE',%s,'FAILURE',now())""",
        (str(correlation),),
    )


async def consume_challenge(
    conn: AsyncConnection, challenge_id: UUID, user_id: int, purpose: str = "LOGIN"
) -> bool:
    cur = await conn.execute(
        """UPDATE grp.auth_challenges SET status='CONSUMED',consumed_at=now()
           WHERE challenge_id=%s AND user_id=%s AND purpose=%s AND status='VERIFYING' AND expires_at>now()
           RETURNING challenge_id""",
        (challenge_id, user_id, purpose),
    )
    return await cur.fetchone() is not None


async def consume_registration(conn: AsyncConnection, challenge_id: UUID) -> bool:
    cur = await conn.execute(
        """UPDATE grp.auth_challenges SET status='CONSUMED',consumed_at=now()
           WHERE challenge_id=%s AND user_id IS NULL AND purpose='REGISTER'
             AND status='VERIFYING' AND expires_at>now() RETURNING challenge_id""",
        (challenge_id,),
    )
    return await cur.fetchone() is not None


async def link_registration(conn: AsyncConnection, challenge_id: UUID, user_id: int) -> bool:
    cur = await conn.execute(
        "UPDATE grp.auth_challenges SET user_id=%s WHERE challenge_id=%s AND status='CONSUMED' AND user_id IS NULL RETURNING challenge_id",
        (user_id, challenge_id),
    )
    return await cur.fetchone() is not None


async def verified_email_exists(conn: AsyncConnection, user_id: int, digest: bytes) -> bool:
    cur = await conn.execute(
        """SELECT 1 FROM grp.auth_challenges WHERE user_id=%s AND purpose='LINK'
           AND channel='EMAIL' AND status='CONSUMED' AND contact_digest=%s LIMIT 1""",
        (user_id, digest),
    )
    return await cur.fetchone() is not None


async def current_email(conn: AsyncConnection, user_id: int, *, lock: bool = False) -> str | None:
    query = (
        "SELECT email FROM grp.users WHERE user_id=%s AND is_active IS TRUE AND is_verified IS TRUE"
    )
    if lock:
        query += " FOR UPDATE"
    cur = await conn.execute(query, (user_id,))
    row = await cur.fetchone()
    return row["email"] if row else None


async def audit_email_verified(conn: AsyncConnection, user_id: int, challenge_id: UUID) -> None:
    await conn.execute(
        """INSERT INTO grp_audit.audit_events (actor_user_id,actor_type,action,entity_type,entity_id,outcome,created_at)
           VALUES (%s,'CITIZEN','EMAIL_VERIFIED','CHALLENGE',%s,'SUCCESS',now())""",
        (user_id, str(challenge_id)),
    )


async def mark_send_failed(conn: AsyncConnection, challenge_id: UUID) -> None:
    cur = await conn.execute(
        """UPDATE grp.auth_challenges SET status='FAILED'
           WHERE challenge_id=%s AND status='SENDING' RETURNING user_id""",
        (challenge_id,),
    )
    row = await cur.fetchone()
    if row is not None:
        await conn.execute(
            """INSERT INTO grp_audit.audit_events
               (actor_user_id,action,entity_type,entity_id,outcome,created_at)
               VALUES (%s,'IDENTITY_SEND_FAILED','CHALLENGE',%s,'FAILURE',now())""",
            (row["user_id"], str(challenge_id)),
        )


async def create_login_session(
    conn: AsyncConnection, user_id: int, user_type: str, digest: bytes
) -> None:
    await conn.execute(
        """INSERT INTO grp.auth_sessions (session_id,user_id,token_digest,authentication_method,created_at,expires_at)
           VALUES (%s,%s,%s,'OTP',now(),now()+interval '8 hours')""",
        (uuid4(), user_id, digest),
    )
    await conn.execute(
        """INSERT INTO grp_audit.audit_events (actor_user_id,actor_type,action,entity_type,entity_id,outcome,created_at)
           VALUES (%s,%s,'LOGIN','USER',%s,'SUCCESS',now())""",
        (user_id, user_type, str(user_id)),
    )
