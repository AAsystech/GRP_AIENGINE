"""Session authorization using the consolidated identity tables."""

from psycopg import AsyncConnection
from uuid import uuid4


async def session_principal(conn: AsyncConnection, digest: bytes) -> dict | None:
    cursor = await conn.execute(
        """SELECT u.user_id, t.type_code, u.employment_status, s.authentication_method,
                  r.role_code, r.is_active AS role_active, d.is_active AS department_active
           FROM grp.auth_sessions s
           JOIN grp.users u ON u.user_id = s.user_id
           JOIN grp.user_type t ON t.user_type_id = u.user_type_id
           LEFT JOIN grp.roles r ON r.role_id=u.role_id
           LEFT JOIN grp.departments d ON d.department_id=u.department_id
           WHERE s.token_digest = %s AND s.revoked_at IS NULL AND s.expires_at > now()
             AND u.is_active IS TRUE AND u.is_verified IS TRUE AND t.is_active IS TRUE""",
        (digest,),
    )
    return await cursor.fetchone()


async def citizen_profile(conn: AsyncConnection, user_id: int) -> dict | None:
    cursor = await conn.execute(
        """SELECT first_name, last_name, email, address_line1, address_line2,
                  postal_code, preferred_language
           FROM grp.users WHERE user_id=%s AND is_active IS TRUE""",
        (user_id,),
    )
    return await cursor.fetchone()


async def revoke_session(conn: AsyncConnection, digest: bytes) -> None:
    await conn.execute(
        "UPDATE grp.auth_sessions SET revoked_at=now() WHERE token_digest=%s AND revoked_at IS NULL",
        (digest,),
    )


async def update_profile(conn: AsyncConnection, user_id: int, profile: dict) -> None:
    await conn.execute(
        """UPDATE grp.users SET first_name=%s, last_name=%s, address_line1=%s,
                  address_line2=%s, postal_code=%s, preferred_language=%s, updated_at=now()
           WHERE user_id=%s AND is_active IS TRUE""",
        (
            profile["first_name"],
            profile["last_name"],
            profile["address_line1"],
            profile["address_line2"],
            profile["postal_code"],
            profile["language"],
            user_id,
        ),
    )
    await conn.execute(
        """INSERT INTO grp_audit.audit_events
           (actor_user_id, actor_type, action, entity_type, entity_id, outcome, created_at)
           VALUES (%s, 'CITIZEN', 'PROFILE_UPDATE', 'USER', %s, 'SUCCESS', now())""",
        (user_id, str(user_id)),
    )


async def update_language(conn: AsyncConnection, user_id: int, language: str) -> None:
    await conn.execute(
        "UPDATE grp.users SET preferred_language=%s, updated_at=now() WHERE user_id=%s",
        (language, user_id),
    )


async def seed_employee_matches(
    conn: AsyncConnection, email: str, seed: tuple[int, int, int, int]
) -> bool:
    user_id, role_id, department_id, org_unit_id = seed
    cur = await conn.execute(
        """SELECT 1 FROM grp.users u
           JOIN grp.user_type t ON t.user_type_id=u.user_type_id AND t.type_code='GOVT_EMP' AND t.is_active IS TRUE
           JOIN grp.roles r ON r.role_id=u.role_id AND r.is_active IS TRUE
           JOIN grp.departments d ON d.department_id=u.department_id AND d.is_active IS TRUE
           WHERE u.user_id=%s AND u.role_id=%s AND u.department_id=%s AND u.org_unit_id=%s
             AND lower(btrim(u.email))=%s AND u.is_active IS TRUE AND u.is_verified IS TRUE
             AND u.verification_method='ADMIN_PROVISIONED' AND u.employment_status='ACTIVE'
             AND NOT EXISTS (SELECT 1 FROM grp.users other WHERE other.user_id<>u.user_id
                             AND lower(btrim(other.email))=%s)""",
        (user_id, role_id, department_id, org_unit_id, email, email),
    )
    return await cur.fetchone() is not None


async def issue_development_session(conn: AsyncConnection, user_id: int, digest: bytes) -> None:
    await conn.execute(
        """INSERT INTO grp.auth_sessions (session_id,user_id,token_digest,authentication_method,created_at,expires_at)
           VALUES (%s,%s,%s,'DEV_EMPLOYEE',now(),now()+interval '8 hours')""",
        (uuid4(), user_id, digest),
    )
    await conn.execute(
        """INSERT INTO grp_audit.audit_events (actor_user_id,actor_type,action,entity_type,entity_id,outcome,created_at)
           VALUES (%s,'GOVT_EMP','DEV_EMPLOYEE_SIGN_IN','USER',%s,'SUCCESS',now())""",
        (user_id, str(user_id)),
    )
