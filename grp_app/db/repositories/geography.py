"""Bounded authoritative geographic hierarchy lookups."""

from psycopg import AsyncConnection


async def service_countries(conn: AsyncConnection) -> list[dict]:
    cursor = await conn.execute(
        """SELECT country_id AS id, country_code AS code, country_name AS label
           FROM grp.countries WHERE is_active IS TRUE AND is_service_country IS TRUE
           ORDER BY country_name, country_id"""
    )
    return list(await cursor.fetchall())


async def unique_service_country(conn: AsyncConnection) -> int | None:
    countries = await service_countries(conn)
    if len(countries) != 1:
        return None
    cursor = await conn.execute(
        "SELECT count(*) AS count FROM grp.org_units WHERE is_active IS TRUE AND parent_org_unit_id IS NULL"
    )
    return countries[0]["id"] if (await cursor.fetchone())["count"] == 1 else None


async def child_areas(conn: AsyncConnection, country_id: int, parent_id: int | None) -> list[dict]:
    if await unique_service_country(conn) != country_id:
        raise ValueError("Geographic country relationship is unavailable")
    if parent_id is not None:
        path = await ancestors(conn, parent_id)
        if not path or path[-1]["parent_org_unit_id"] is not None:
            raise ValueError("Invalid geographic parent")
    cursor = await conn.execute(
        """SELECT org_unit_id AS id, %s::bigint AS country_id, parent_org_unit_id AS parent_id,
                  org_type AS kind, org_name AS label
           FROM grp.org_units WHERE parent_org_unit_id IS NOT DISTINCT FROM %s AND is_active IS TRUE
           ORDER BY org_name,org_unit_id LIMIT 1001""",
        (country_id, parent_id),
    )
    rows = list(await cursor.fetchall())
    if len(rows) > 1000:
        raise ValueError("Geographic result exceeds supported bounds")
    return rows


async def search_locations(conn: AsyncConnection, query: str, limit: int = 20) -> list[dict]:
    query = query.strip()
    if len(query) < 2 or len(query) > 160 or not 1 <= limit <= 50:
        raise ValueError("Invalid geographic query")
    escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    cursor = await conn.execute(
        """SELECT org_unit_id, org_type, org_name, org_code, parent_org_unit_id
           FROM grp.org_units
           WHERE is_active IS TRUE AND org_name ILIKE %s ESCAPE '\\'
           ORDER BY org_name, org_unit_id LIMIT %s""",
        (f"%{escaped}%", limit),
    )
    return list(await cursor.fetchall())


async def ancestors(conn: AsyncConnection, org_unit_id: int) -> list[dict]:
    if org_unit_id <= 0:
        raise ValueError("Invalid geographic identifier")
    cursor = await conn.execute(
        """WITH RECURSIVE hierarchy AS (
             SELECT org_unit_id, org_type, org_name, parent_org_unit_id,
                    ARRAY[org_unit_id] AS visited, 0 AS depth
             FROM grp.org_units WHERE org_unit_id = %s AND is_active IS TRUE
             UNION ALL
             SELECT p.org_unit_id, p.org_type, p.org_name, p.parent_org_unit_id,
                    h.visited || p.org_unit_id, h.depth + 1
             FROM grp.org_units p JOIN hierarchy h ON p.org_unit_id = h.parent_org_unit_id
             WHERE p.is_active IS TRUE AND NOT p.org_unit_id = ANY(h.visited) AND h.depth < 20
           )
           SELECT org_unit_id, org_type, org_name, parent_org_unit_id, depth
           FROM hierarchy ORDER BY depth""",
        (org_unit_id,),
    )
    return list(await cursor.fetchall())


async def location_details(conn: AsyncConnection, org_unit_id: int) -> dict | None:
    cur = await conn.execute(
        """SELECT org_unit_id,org_type,org_name,org_code,parent_org_unit_id
           FROM grp.org_units WHERE org_unit_id=%s AND is_active IS TRUE""",
        (org_unit_id,),
    )
    return await cur.fetchone()


async def location_children(conn: AsyncConnection, org_unit_id: int, limit: int) -> list[dict]:
    cur = await conn.execute(
        """SELECT org_unit_id,org_type,org_name,org_code,parent_org_unit_id
           FROM grp.org_units WHERE parent_org_unit_id=%s AND is_active IS TRUE
           ORDER BY org_name,org_unit_id LIMIT %s""",
        (org_unit_id, limit),
    )
    return list(await cur.fetchall())
