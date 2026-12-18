"""Bounded, non-contact reference data for agent investigations."""

from psycopg import AsyncConnection


async def lease_is_live(conn: AsyncConnection, run_id, ticket_id: int, owner: str, token) -> bool:
    cur = await conn.execute(
        """SELECT 1 FROM grp.ai_runs WHERE run_id=%s AND ticket_id=%s AND status='RUNNING'
           AND lease_owner=%s AND lease_token=%s AND lease_until>clock_timestamp() FOR SHARE""",
        (run_id, ticket_id, owner, token),
    )
    return await cur.fetchone() is not None


async def synthetic_context_is_current(conn: AsyncConnection, scope, context) -> bool:
    cur = await conn.execute(
        """SELECT t.created_by_user_id,t.raw_text,t.input_mode,r.input_data->'synthetic_fixture' AS marker,
                  r.input_data->'external_ai_consent' AS consent,
                  r.input_data->'transcript'->>'signature' AS transcript_signature
           FROM grp.ai_runs r JOIN grp.tickets t ON t.ticket_id=r.ticket_id
           WHERE r.run_id=%s AND r.ticket_id=%s AND r.status='RUNNING'
             AND r.lease_owner=%s AND r.lease_token=%s AND r.lease_until>clock_timestamp()
             AND r.initiated_by_user_id=t.created_by_user_id AND t.input_mode IN ('TEXT','VOICE')
           FOR SHARE OF r,t""",
        (scope.run_id, scope.ticket_id, scope.lease_owner, scope.lease_token),
    )
    row = await cur.fetchone()
    from grp_app.providers.openrouter import GrievanceContext

    if isinstance(context, GrievanceContext):
        return bool(
            row
            and row["consent"] is True
            and row["created_by_user_id"] == context.user_id
            and (
                (
                    row["input_mode"] == "TEXT"
                    and context.transcript is None
                    and row["raw_text"] == context.source_text
                )
                or (
                    row["input_mode"] == "VOICE"
                    and context.transcript is not None
                    and row["raw_text"] == context.transcript
                    and row["transcript_signature"] == context.transcript_signature
                )
            )
        )
    return bool(
        row
        and row["created_by_user_id"] == context.user_id
        and row["marker"] == {"fixture_id": context.fixture_id, "signature": context.signature}
        and (
            (
                row["input_mode"] == "TEXT"
                and context.transcript is None
                and context.transcript_signature is None
                and row["raw_text"] == context.source_text
            )
            or (
                row["input_mode"] == "VOICE"
                and context.transcript is not None
                and row["raw_text"] == context.transcript
                and row["transcript_signature"] == context.transcript_signature
            )
        )
    )


async def registered_geography(conn: AsyncConnection, ticket_id: int) -> int | None:
    cur = await conn.execute(
        """SELECT u.org_unit_id FROM grp.tickets t JOIN grp.users u ON u.user_id=t.created_by_user_id
           WHERE t.ticket_id=%s""",
        (ticket_id,),
    )
    row = await cur.fetchone()
    return row["org_unit_id"] if row else None


async def departments(conn: AsyncConnection) -> list[dict]:
    cur = await conn.execute(
        """SELECT department_id,department_code,department_name,left(description,500) AS description FROM grp.departments
           WHERE is_active IS TRUE ORDER BY department_name,department_id LIMIT 100"""
    )
    return list(await cur.fetchall())


async def department_details(conn: AsyncConnection, department_id: int) -> dict | None:
    cur = await conn.execute(
        """SELECT department_id,department_code,department_name,
                  left(description,500) AS description FROM grp.departments
           WHERE department_id=%s AND is_active IS TRUE""",
        (department_id,),
    )
    return await cur.fetchone()


async def designations(conn: AsyncConnection, department_id: int | None) -> list[dict]:
    cur = await conn.execute(
        """SELECT DISTINCT r.role_id,r.role_code,r.role_name,left(r.description,500) AS description FROM grp.roles r
           JOIN grp.user_type t ON t.user_type_id=r.user_type_id
           WHERE t.type_code='GOVT_EMP' AND t.is_active IS TRUE AND r.is_active IS TRUE
             AND (%s::bigint IS NULL OR EXISTS (SELECT 1 FROM grp.users u
                  WHERE u.role_id=r.role_id AND u.department_id=%s AND u.is_active IS TRUE))
           ORDER BY r.role_name,r.role_id LIMIT 100""",
        (department_id, department_id),
    )
    return list(await cur.fetchall())


async def employees(
    conn: AsyncConnection,
    department_id: int | None,
    role_id: int | None,
    org_unit_id: int | None,
    limit: int,
) -> list[dict]:
    cur = await conn.execute(
        """SELECT u.user_id,u.org_unit_id,u.department_id,u.role_id,
                  r.role_name,d.department_name
           FROM grp.users u JOIN grp.user_type t ON t.user_type_id=u.user_type_id
           JOIN grp.roles r ON r.role_id=u.role_id JOIN grp.departments d ON d.department_id=u.department_id
           WHERE t.type_code='GOVT_EMP' AND t.is_active IS TRUE AND u.is_active IS TRUE
             AND u.is_verified IS TRUE AND u.employment_status='ACTIVE' AND u.availability_status='AVAILABLE'
             AND r.is_active IS TRUE AND d.is_active IS TRUE
             AND (%s::bigint IS NULL OR u.department_id=%s)
             AND (%s::bigint IS NULL OR u.role_id=%s)
             AND (%s::bigint IS NULL OR u.org_unit_id IN (
                 WITH RECURSIVE ancestry AS (
                   SELECT org_unit_id,parent_org_unit_id,ARRAY[org_unit_id] AS seen,0 AS depth
                   FROM grp.org_units WHERE org_unit_id=%s AND is_active IS TRUE
                   UNION ALL
                   SELECT p.org_unit_id,p.parent_org_unit_id,a.seen||p.org_unit_id,a.depth+1
                   FROM grp.org_units p JOIN ancestry a ON p.org_unit_id=a.parent_org_unit_id
                   WHERE p.is_active IS TRUE AND NOT p.org_unit_id=ANY(a.seen) AND a.depth<20
                 ) SELECT org_unit_id FROM ancestry
             ))
           ORDER BY u.user_id LIMIT %s""",
        (department_id, department_id, role_id, role_id, org_unit_id, org_unit_id, limit),
    )
    return list(await cur.fetchall())


async def employee_jurisdiction(conn: AsyncConnection, user_id: int) -> dict | None:
    cur = await conn.execute(
        """SELECT u.user_id,u.org_unit_id,u.department_id,u.role_id FROM grp.users u
           JOIN grp.user_type t ON t.user_type_id=u.user_type_id
           JOIN grp.roles r ON r.role_id=u.role_id JOIN grp.departments d ON d.department_id=u.department_id
           WHERE u.user_id=%s AND t.type_code='GOVT_EMP' AND t.is_active IS TRUE
             AND u.is_active IS TRUE AND u.is_verified IS TRUE AND u.employment_status='ACTIVE'
             AND u.availability_status='AVAILABLE' AND r.is_active IS TRUE AND d.is_active IS TRUE""",
        (user_id,),
    )
    return await cur.fetchone()


async def employee_details(conn: AsyncConnection, user_id: int) -> dict | None:
    """Return only active, eligible official reference data, never contact details."""
    cur = await conn.execute(
        """SELECT u.user_id,u.org_unit_id,u.department_id,u.role_id,
                  r.role_name,d.department_name
           FROM grp.users u JOIN grp.user_type t ON t.user_type_id=u.user_type_id
           JOIN grp.roles r ON r.role_id=u.role_id
           JOIN grp.departments d ON d.department_id=u.department_id
           WHERE u.user_id=%s AND t.type_code='GOVT_EMP' AND t.is_active IS TRUE
             AND u.is_active IS TRUE AND u.is_verified IS TRUE AND u.employment_status='ACTIVE'
             AND u.availability_status='AVAILABLE' AND r.is_active IS TRUE AND d.is_active IS TRUE""",
        (user_id,),
    )
    return await cur.fetchone()
