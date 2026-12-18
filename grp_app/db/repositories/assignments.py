"""Employee views scoped to current assignments."""

from psycopg import AsyncConnection


async def dashboard(conn: AsyncConnection, user_id: int) -> dict | None:
    cursor = await conn.execute(
        """SELECT u.first_name, u.last_name, u.preferred_language,
                  u.availability_status, r.role_name AS designation, r.role_code,
                  d.department_name
           FROM grp.users u JOIN grp.user_type t ON t.user_type_id=u.user_type_id
           JOIN grp.roles r ON r.role_id=u.role_id AND r.is_active IS TRUE
           JOIN grp.departments d ON d.department_id=u.department_id AND d.is_active IS TRUE
           WHERE u.user_id=%s AND t.type_code='GOVT_EMP' AND u.is_active IS TRUE
             AND u.is_verified IS TRUE AND u.employment_status='ACTIVE'""",
        (user_id,),
    )
    row = await cursor.fetchone()
    if row is None:
        return None
    cursor = await conn.execute(
        """SELECT t.ticket_id, t.ticket_number, t.title, t.current_status, t.priority, t.created_at
           FROM grp.ticket_assignments a JOIN grp.tickets t ON t.ticket_id=a.ticket_id
           WHERE a.assigned_to_user_id=%s AND a.unassigned_at IS NULL
           ORDER BY t.created_at DESC, t.ticket_id DESC LIMIT 100""",
        (user_id,),
    )
    queue = list(await cursor.fetchall())
    return {
        **row,
        "department_names": [row["department_name"]],
        "roles": [row["role_code"]],
        "permissions": [],
        "work_queue": queue,
    }


async def assigned_case(conn: AsyncConnection, user_id: int, ticket_id: int) -> dict | None:
    cursor = await conn.execute(
        """SELECT t.ticket_id, t.ticket_number, t.title, t.raw_text AS description,
                  t.current_status, t.priority, t.created_at, t.input_language AS language_code,
                  t.org_unit_id AS incident_area_id, g.org_name AS area_label,
                  d.department_name, t.routing_status AS routing_state
           FROM grp.ticket_assignments a JOIN grp.tickets t ON t.ticket_id=a.ticket_id
           LEFT JOIN grp.org_units g ON g.org_unit_id=t.org_unit_id
           LEFT JOIN grp.departments d ON d.department_id=t.department_id
           WHERE a.assigned_to_user_id=%s AND a.ticket_id=%s AND a.unassigned_at IS NULL""",
        (user_id, ticket_id),
    )
    return await cursor.fetchone()
