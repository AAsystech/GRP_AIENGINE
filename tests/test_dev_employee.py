import asyncio
import base64
import os
import selectors
import sys
from contextlib import asynccontextmanager
from uuid import uuid4

import httpx
import psycopg
import pytest
from psycopg.rows import dict_row

from grp_app.auth import dev_employee
from grp_app.config import AppConfig
from grp_app.identity_contracts import new_session_token, session_digest
from grp_app.main import app


def test_pinned_seed_is_read_in_place_and_tampering_fails(tmp_path, monkeypatch):
    assert len(dev_employee.approved_seed_directory()) == 126
    path = tmp_path / "seed.sql"
    path.write_text("tampered", encoding="utf-8")
    monkeypatch.setattr(dev_employee, "SEED_PATH", path)
    assert dev_employee.approved_seed_directory() == {}


@pytest.mark.skipif(not os.getenv("GRP_STAGE2_TEST_PASSWORD"), reason="local DB test not enabled")
def test_local_development_session_is_scoped_and_revoked_by_mode(monkeypatch):
    async def exercise():
        try:
            conn = await psycopg.AsyncConnection.connect(
                host="127.0.0.1",
                port=55435,
                dbname="grp_dev",
                user="grp_app",
                password=os.environ["GRP_STAGE2_TEST_PASSWORD"],
                row_factory=dict_row,
            )
        except psycopg.Error:
            pytest.fail("Unable to connect to the local test database", pytrace=False)

        class Pool:
            @asynccontextmanager
            async def connection(self):
                yield conn

        class NoProvider:
            configured = False

        def key(number):
            return base64.b64encode(bytes([number]) * 32).decode()

        config = AppConfig(
            _env_file=None,
            database_url="postgresql://grp_app:test@127.0.0.1:55435/grp_dev",
            identity_challenge_encryption_key=key(1),
            identity_binding_hmac_key=key(2),
            identity_session_hmac_key=key(3),
            dev_employee_auto_login=True,
        )
        for name in (
            "CI",
            "KUBERNETES_SERVICE_HOST",
            "AWS_EXECUTION_ENV",
            "WEBSITE_INSTANCE_ID",
            "DYNO",
        ):
            monkeypatch.delenv(name, raising=False)
        app.state.db_pool, app.state.msg91, app.state.config = Pool(), NoProvider(), config
        try:
            await conn.execute("BEGIN")
            email = f"synthetic-{uuid4().hex}@example.invalid"
            cur = await conn.execute(
                """INSERT INTO grp.users (user_type_id,role_id,department_id,org_unit_id,email,first_name,last_name,
                                          preferred_language,is_active,is_verified,verification_method,employment_status,availability_status)
                   SELECT u.user_type_id,u.role_id,u.department_id,u.org_unit_id,%s,'Synthetic','Employee','en',
                          true,true,'ADMIN_PROVISIONED','ACTIVE','AVAILABLE'
                   FROM grp.users u JOIN grp.user_type t ON t.user_type_id=u.user_type_id
                   WHERE t.type_code='GOVT_EMP' AND u.is_active IS TRUE LIMIT 1
                   RETURNING user_id,role_id,department_id,org_unit_id""",
                (email,),
            )
            employee = await cur.fetchone()
            approved = (
                employee["user_id"],
                employee["role_id"],
                employee["department_id"],
                employee["org_unit_id"],
            )
            monkeypatch.setattr(dev_employee, "approved_seed_directory", lambda: {email: approved})
            transport = httpx.ASGITransport(app=app, client=("127.0.0.1", 12345))
            async with httpx.AsyncClient(
                transport=transport, base_url="http://127.0.0.1"
            ) as client:
                direct = await client.post(
                    "/api/v1/identity/login/challenges", json={"contact": email}
                )
                assert direct.status_code == 200 and direct.json() == {
                    "status": "authenticated",
                    "landing": "officer",
                }
                assert (await client.get("/api/v1/staff/dashboard")).status_code == 200
                assert (
                    await client.post("/api/v1/identity/language", json={"language": "te"})
                ).status_code == 200
                assert (await client.get("/api/v1/staff/dashboard")).json()[
                    "preferred_language"
                ] == "te"
                cur = await conn.execute(
                    "SELECT authentication_method FROM grp.auth_sessions WHERE user_id=%s",
                    (employee["user_id"],),
                )
                assert (await cur.fetchone())["authentication_method"] == "DEV_EMPLOYEE"
                cur = await conn.execute(
                    "SELECT count(*) AS count FROM grp_audit.audit_events WHERE actor_user_id=%s AND action='DEV_EMPLOYEE_SIGN_IN'",
                    (employee["user_id"],),
                )
                assert (await cur.fetchone())["count"] == 1
                config.dev_employee_auto_login = False
                assert (await client.get("/api/v1/staff/dashboard")).status_code == 401
                config.dev_employee_auto_login = True
                config.app_env = "production"
                assert (await client.get("/api/v1/staff/dashboard")).status_code == 401
                config.app_env = "development"
                assert (
                    await client.get(
                        "/api/v1/staff/dashboard", headers={"x-forwarded-for": "127.0.0.1"}
                    )
                ).status_code == 401
                assert (
                    await client.post(
                        "/api/v1/identity/login/challenges",
                        json={"contact": f"unknown-{uuid4().hex}@example.invalid"},
                    )
                ).status_code == 503
            citizen_email = f"citizen-{uuid4().hex}@example.invalid"
            cur = await conn.execute(
                """INSERT INTO grp.users (user_type_id,email,is_active,is_verified)
                   SELECT user_type_id,%s,true,true FROM grp.user_type WHERE type_code='CITIZEN'
                   RETURNING user_id""",
                (citizen_email,),
            )
            citizen_id = (await cur.fetchone())["user_id"]
            admin_email = f"admin-{uuid4().hex}@example.invalid"
            cur = await conn.execute(
                """INSERT INTO grp.users (user_type_id,role_id,email,is_active,is_verified)
                   SELECT t.user_type_id,r.role_id,%s,true,true FROM grp.user_type t
                   JOIN grp.roles r ON r.user_type_id=t.user_type_id
                   WHERE t.type_code='SYSTEM_USER' AND r.role_code='SYSTEM_ADMIN' RETURNING user_id""",
                (admin_email,),
            )
            admin_id = (await cur.fetchone())["user_id"]
            directory = {
                email: approved,
                citizen_email: (citizen_id, *approved[1:]),
                admin_email: (admin_id, *approved[1:]),
            }
            monkeypatch.setattr(dev_employee, "approved_seed_directory", lambda: directory)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://127.0.0.1"
            ) as client:
                for contact in (citizen_email, admin_email):
                    assert (
                        await client.post(
                            "/api/v1/identity/login/challenges", json={"contact": contact}
                        )
                    ).status_code == 503
                    assert not client.cookies.get("grp_session")
                admin_token = new_session_token()
                await conn.execute(
                    """INSERT INTO grp.auth_sessions
                       (session_id,user_id,token_digest,authentication_method,created_at,expires_at)
                       VALUES (%s,%s,%s,'OTP',now(),now()+interval '1 hour')""",
                    (uuid4(), admin_id, session_digest(admin_token, bytes([3]) * 32)),
                )
                client.cookies.set("grp_session", admin_token)
                access = await client.get("/api/v1/identity/access")
                assert access.status_code == 200
                assert set(access.json()["roles"]) == {"SYSTEM_USER", "SYSTEM_ADMIN"}
                assert access.json()["permissions"] == []
                assert (await client.get("/api/v1/grievances")).status_code == 401
                assert (await client.get("/api/v1/staff/dashboard")).status_code == 401
                assert (await client.post("/api/v1/identity/logout")).status_code == 200
                assert (await client.get("/api/v1/identity/access")).status_code == 401
            remote = httpx.ASGITransport(app=app, client=("203.0.113.1", 12345))
            async with httpx.AsyncClient(transport=remote, base_url="http://127.0.0.1") as client:
                assert (
                    await client.post("/api/v1/identity/login/challenges", json={"contact": email})
                ).status_code == 503
        finally:
            await conn.rollback()
            await conn.close()

    if sys.platform == "win32":
        asyncio.run(
            exercise(), loop_factory=lambda: asyncio.SelectorEventLoop(selectors.SelectSelector())
        )
    else:
        asyncio.run(exercise())


@pytest.mark.skipif(not os.getenv("GRP_STAGE2_TEST_PASSWORD"), reason="local DB test not enabled")
def test_approved_seeded_employee_can_use_local_test_sign_in(monkeypatch):
    async def exercise():
        try:
            conn = await psycopg.AsyncConnection.connect(
                host="127.0.0.1",
                port=55435,
                dbname="grp_dev",
                user="grp_app",
                password=os.environ["GRP_STAGE2_TEST_PASSWORD"],
                row_factory=dict_row,
            )
        except psycopg.Error:
            pytest.fail("Unable to connect to the local test database", pytrace=False)

        class Pool:
            @asynccontextmanager
            async def connection(self):
                yield conn

        class NoProvider:
            configured = False

        def key(number):
            return base64.b64encode(bytes([number]) * 32).decode()

        config = AppConfig(
            _env_file=None,
            database_url="postgresql://grp_app:test@127.0.0.1:55435/grp_dev",
            identity_challenge_encryption_key=key(1),
            identity_binding_hmac_key=key(2),
            identity_session_hmac_key=key(3),
            dev_employee_auto_login=True,
        )
        for name in (
            "CI",
            "KUBERNETES_SERVICE_HOST",
            "AWS_EXECUTION_ENV",
            "WEBSITE_INSTANCE_ID",
            "DYNO",
        ):
            monkeypatch.delenv(name, raising=False)
        app.state.db_pool, app.state.msg91, app.state.config = Pool(), NoProvider(), config
        try:
            await conn.execute("BEGIN")
            email, seed = next(iter(dev_employee.approved_seed_directory().items()))
            cur = await conn.execute(
                """SELECT user_type_id,role_id,department_id,org_unit_id,is_active,is_verified,verification_method
                   FROM grp.users WHERE user_id=%s""",
                (seed[0],),
            )
            before = await cur.fetchone()
            transport = httpx.ASGITransport(app=app, client=("127.0.0.1", 12345))
            async with httpx.AsyncClient(
                transport=transport, base_url="http://127.0.0.1"
            ) as client:
                response = await client.post(
                    "/api/v1/identity/login/challenges", json={"contact": email}
                )
                assert response.status_code == 200 and response.json()["status"] == "authenticated"
                assert (await client.get("/api/v1/staff/dashboard")).status_code == 200
                digest = session_digest(client.cookies.get("grp_session"), bytes([3]) * 32)
                cur = await conn.execute(
                    "SELECT count(*) AS count FROM grp.auth_sessions WHERE user_id=%s AND token_digest=%s AND authentication_method='DEV_EMPLOYEE'",
                    (seed[0], digest),
                )
                assert (await cur.fetchone())["count"] == 1
                cur = await conn.execute(
                    """SELECT user_type_id,role_id,department_id,org_unit_id,is_active,is_verified,verification_method
                       FROM grp.users WHERE user_id=%s""",
                    (seed[0],),
                )
                assert await cur.fetchone() == before
        finally:
            await conn.rollback()
            await conn.close()

    if sys.platform == "win32":
        asyncio.run(
            exercise(), loop_factory=lambda: asyncio.SelectorEventLoop(selectors.SelectSelector())
        )
    else:
        asyncio.run(exercise())
