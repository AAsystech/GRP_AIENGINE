"""Registration data integrity checks for the consolidated schema."""

from psycopg import AsyncConnection

from grp_app.db.repositories.geography import unique_service_country


async def valid_geography(conn: AsyncConnection, profile) -> bool:
    # The approved initial seed contains a single service country and one root.
    # Fail closed if the schema is later populated in a way that makes this association ambiguous.
    if await unique_service_country(conn) != profile.country_id:
        return False
    selected = [
        profile.state_area_id,
        profile.district_area_id,
        profile.sub_district_area_id,
        profile.local_body_area_id,
    ]
    if profile.city_area_id is not None:
        selected.append(profile.city_area_id)
    if len(set(selected)) != len(selected):
        return False
    cur = await conn.execute(
        """SELECT org_unit_id,org_type,parent_org_unit_id FROM grp.org_units
           WHERE org_unit_id=ANY(%s) AND is_active IS TRUE""",
        (selected,),
    )
    rows = {row["org_unit_id"]: row for row in await cur.fetchall()}
    if len(rows) != len(selected):
        return False
    expected = [{"STATE"}, {"DISTRICT"}, {"SUB_DISTRICT"}, {"LOCAL_BODY"}, {"CITY", "VILLAGE"}]
    for index, unit_id in enumerate(selected):
        row = rows[unit_id]
        if row["org_type"] not in expected[index]:
            return False
        if row["parent_org_unit_id"] != (None if index == 0 else selected[index - 1]):
            return False
    return True


async def contact_collision(conn: AsyncConnection, phone: str, email: str | None) -> bool:
    cur = await conn.execute(
        """SELECT 1 FROM grp.users WHERE
           (phone IS NOT NULL AND regexp_replace(phone,'[^0-9]','','g')=%s)
           OR (%s::text IS NOT NULL AND lower(btrim(email))=lower(%s)) LIMIT 1""",
        (phone[1:], email, email),
    )
    return await cur.fetchone() is not None


async def lock_contacts(conn: AsyncConnection, digests: list[bytes]) -> None:
    for digest in sorted(set(digests)):
        await conn.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
            ("grp-register-" + digest.hex(),),
        )


async def create_citizen(conn: AsyncConnection, profile, phone: str, email: str | None) -> int:
    cur = await conn.execute(
        """INSERT INTO grp.users (user_type_id, first_name, last_name, phone, email, country_id,
                  org_unit_id, address_line1, address_line2, postal_code, preferred_language,
                  is_active, is_verified, verification_method, verified_at, created_at, updated_at)
           SELECT user_type_id,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,true,true,'MOBILE_OTP',now(),now(),now()
           FROM grp.user_type WHERE type_code='CITIZEN' AND is_active IS TRUE RETURNING user_id""",
        (
            profile.first_name,
            profile.last_name,
            phone,
            email,
            profile.country_id,
            profile.city_area_id or profile.local_body_area_id,
            profile.address_line1,
            profile.address_line2,
            profile.postal_code,
            profile.language,
        ),
    )
    row = await cur.fetchone()
    if row is None:
        raise ValueError("Citizen account type unavailable")
    return row["user_id"]


async def audit_registration(conn: AsyncConnection, user_id: int) -> None:
    await conn.execute(
        """INSERT INTO grp_audit.audit_events (actor_user_id,actor_type,action,entity_type,entity_id,outcome,created_at)
           VALUES (%s,'CITIZEN','CITIZEN_REGISTERED','USER',%s,'SUCCESS',now())""",
        (user_id, str(user_id)),
    )
