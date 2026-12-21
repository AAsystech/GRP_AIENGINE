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

from grp_app.config import AppConfig
from grp_app.db.repositories.registration import lock_contacts
from grp_app.main import app
from grp_app.providers.msg91 import Msg91Error, Msg91HttpError, Msg91Uncertain


@pytest.mark.skipif(not os.getenv("GRP_STAGE2_TEST_PASSWORD"), reason="local DB test not enabled")
def test_mobile_registration_binds_profile_and_requires_separate_login(caplog):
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

        class Provider:
            configured = True
            sent = 0
            fail_next_send = False

            async def send(self, contact):
                self.sent += 1
                if self.fail_next_send:
                    self.fail_next_send = False
                    raise Msg91HttpError(401)
                return "synthetic-provider-reference"

            async def verify(self, reference, otp, contact):
                if otp == "888888":
                    raise Msg91Uncertain("sanitized provider failure")
                if reference != "synthetic-provider-reference" or otp != "123456":
                    raise Msg91Error("rejected")

        def key(number):
            return base64.b64encode(bytes([number]) * 32).decode()

        config = AppConfig(
            _env_file=None,
            database_url="postgresql://grp_app:test@127.0.0.1:55435/grp_dev",
            identity_challenge_encryption_key=key(1),
            identity_binding_hmac_key=key(2),
            identity_session_hmac_key=key(3),
        )
        app.state.db_pool, app.state.msg91, app.state.config = Pool(), Provider(), config
        try:
            await conn.execute("BEGIN")
            cur = await conn.execute(
                "SELECT country_id FROM grp.countries WHERE is_active IS TRUE AND is_service_country IS TRUE"
            )
            country = (await cur.fetchone())["country_id"]
            cur = await conn.execute(
                """SELECT s.org_unit_id AS state,d.org_unit_id AS district,m.org_unit_id AS subdistrict,
                          l.org_unit_id AS localbody,v.org_unit_id AS village
                   FROM grp.org_units v JOIN grp.org_units l ON l.org_unit_id=v.parent_org_unit_id
                   JOIN grp.org_units m ON m.org_unit_id=l.parent_org_unit_id
                   JOIN grp.org_units d ON d.org_unit_id=m.parent_org_unit_id
                   JOIN grp.org_units s ON s.org_unit_id=d.parent_org_unit_id
                   WHERE v.org_type='VILLAGE' AND v.is_active IS TRUE AND l.is_active IS TRUE
                     AND m.is_active IS TRUE AND d.is_active IS TRUE AND s.is_active IS TRUE LIMIT 1"""
            )
            geo = await cur.fetchone()
            phone = f"+1{uuid4().int % 10**10:010d}"
            profile = {
                "first_name": "Synthetic",
                "last_name": "Citizen",
                "mobile": phone,
                "email": f"synthetic-{uuid4().hex}@example.invalid",
                "country_id": country,
                "state_area_id": geo["state"],
                "district_area_id": geo["district"],
                "sub_district_area_id": geo["subdistrict"],
                "local_body_area_id": geo["localbody"],
                "city_area_id": None,
                "address_line1": "Synthetic address",
                "address_line2": None,
                "postal_code": "000000",
                "language": "en",
            }
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client:
                countries = await client.get("/api/v1/geography/countries")
                assert countries.status_code == 200 and any(
                    item["id"] == country for item in countries.json()
                )
                root_areas = await client.get(
                    "/api/v1/geography/areas", params={"country_id": country}
                )
                assert root_areas.status_code == 200 and any(
                    item["id"] == geo["state"] for item in root_areas.json()
                )
                child_areas = await client.get(
                    "/api/v1/geography/areas",
                    params={"country_id": country, "parent_id": geo["localbody"]},
                )
                assert child_areas.status_code == 200 and any(
                    item["id"] == geo["village"] and item["kind"] == "VILLAGE"
                    for item in child_areas.json()
                )
                invalid_geo = profile | {"district_area_id": geo["state"]}
                assert (
                    await client.post("/api/v1/identity/registration/challenges", json=invalid_geo)
                ).status_code == 400
                assert app.state.msg91.sent == 0
                app.state.msg91.fail_next_send = True
                failed = await client.post("/api/v1/identity/registration/challenges", json=profile)
                assert failed.status_code == 200 and "private" not in failed.text
                cur = await conn.execute(
                    """SELECT c.status,a.outcome,a.actor_user_id FROM grp.auth_challenges c
                       JOIN grp_audit.audit_events a ON a.entity_id=c.challenge_id::text
                       WHERE c.challenge_id=%s AND a.action='IDENTITY_SEND_FAILED'""",
                    (failed.json()["challenge_id"],),
                )
                assert await cur.fetchone() == {
                    "status": "FAILED",
                    "outcome": "FAILURE",
                    "actor_user_id": None,
                }
                assert "operation=send category=authentication provider_status=401" in caplog.text
                assert f"correlation_id={failed.json()['challenge_id']}" in caplog.text
                for private in (
                    phone,
                    profile["first_name"],
                    profile["address_line1"],
                    profile["email"],
                ):
                    assert private not in caplog.text
                uncertain = await client.post(
                    "/api/v1/identity/registration/challenges", json=profile
                )
                uncertain_request = {
                    "challenge_id": uncertain.json()["challenge_id"],
                    "profile": profile,
                    "otp": "888888",
                }
                assert (
                    await client.post(
                        "/api/v1/identity/registration/verify", json=uncertain_request
                    )
                ).status_code == 400
                uncertain_request["otp"] = "123456"
                assert (
                    await client.post(
                        "/api/v1/identity/registration/verify", json=uncertain_request
                    )
                ).status_code == 400
                cur = await conn.execute(
                    "SELECT status FROM grp.auth_challenges WHERE challenge_id=%s",
                    (uncertain_request["challenge_id"],),
                )
                assert (await cur.fetchone())["status"] == "UNCERTAIN"
                started = await client.post(
                    "/api/v1/identity/registration/challenges", json=profile
                )
                assert started.status_code == 200 and not client.cookies.get("grp_session")
                challenge = started.json()["challenge_id"]
                request = {
                    "challenge_id": challenge,
                    "profile": profile | {"first_name": "Changed"},
                    "otp": "123456",
                }
                assert (
                    await client.post("/api/v1/identity/registration/verify", json=request)
                ).status_code == 400
                request["profile"] = profile
                request["otp"] = "000000"
                assert (
                    await client.post("/api/v1/identity/registration/verify", json=request)
                ).status_code == 400
                request["otp"] = "123456"
                result = await client.post("/api/v1/identity/registration/verify", json=request)
                assert result.status_code == 200 and result.json()["next_step"] == "sign_in"
                assert not client.cookies.get("grp_session")
                assert (
                    await client.post("/api/v1/identity/registration/verify", json=request)
                ).status_code == 400
                cur = await conn.execute(
                    "SELECT user_id,is_verified,org_unit_id FROM grp.users WHERE phone=%s", (phone,)
                )
                citizen = await cur.fetchone()
                assert citizen["is_verified"] and citizen["org_unit_id"] == geo["localbody"]
                cur = await conn.execute(
                    "SELECT count(*) AS count FROM grp.auth_sessions WHERE user_id=%s",
                    (citizen["user_id"],),
                )
                assert (await cur.fetchone())["count"] == 0
                issued_before = app.state.msg91.sent
                duplicate = await client.post(
                    "/api/v1/identity/registration/challenges", json=profile
                )
                assert duplicate.status_code == 200 and app.state.msg91.sent == issued_before
                assert (
                    await client.post(
                        "/api/v1/identity/registration/verify",
                        json={
                            "challenge_id": duplicate.json()["challenge_id"],
                            "profile": profile,
                            "otp": "123456",
                        },
                    )
                ).status_code == 400
                login = await client.post(
                    "/api/v1/identity/login/challenges", json={"contact": phone}
                )
                assert (
                    await client.post(
                        "/api/v1/identity/login/verify",
                        json={
                            "challenge_id": login.json()["challenge_id"],
                            "contact": phone,
                            "otp": "123456",
                        },
                    )
                ).status_code == 200
                assert (await client.get("/api/v1/identity/me")).json()["email_verified"] is False
                root_name = next(
                    item["label"] for item in root_areas.json() if item["id"] == geo["state"]
                )
                results = await client.get("/api/v1/geography/search", params={"query": root_name})
                assert results.status_code == 200 and any(
                    item["area_id"] == geo["state"] for item in results.json()
                )
                village_profile = profile | {
                    "mobile": f"+91{uuid4().int % 10**10:010d}",
                    "email": None,
                    "city_area_id": geo["village"],
                }
                village = await client.post(
                    "/api/v1/identity/registration/challenges", json=village_profile
                )
                assert village.status_code == 200
                assert (
                    await client.post(
                        "/api/v1/identity/registration/verify",
                        json={
                            "challenge_id": village.json()["challenge_id"],
                            "profile": village_profile,
                            "otp": "123456",
                        },
                    )
                ).status_code == 200
                cur = await conn.execute(
                    "SELECT org_unit_id FROM grp.users WHERE phone=%s", (village_profile["mobile"],)
                )
                assert (await cur.fetchone())["org_unit_id"] == geo["village"]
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
def test_registration_contact_lock_serializes_writers():
    async def connect():
        try:
            return await psycopg.AsyncConnection.connect(
                host="127.0.0.1",
                port=55435,
                dbname="grp_dev",
                user="grp_app",
                password=os.environ["GRP_STAGE2_TEST_PASSWORD"],
                row_factory=dict_row,
            )
        except psycopg.Error:
            pytest.fail("Unable to connect to the local test database", pytrace=False)

    async def exercise():
        first, second = await connect(), await connect()
        digest = os.urandom(32)
        lock_name = "grp-register-" + digest.hex()
        try:
            async with first.transaction():
                await lock_contacts(first, [digest])
                cur = await second.execute(
                    "SELECT pg_try_advisory_xact_lock(hashtextextended(%s,0)) AS acquired",
                    (lock_name,),
                )
                assert not (await cur.fetchone())["acquired"]
                await second.rollback()
            cur = await second.execute(
                "SELECT pg_try_advisory_xact_lock(hashtextextended(%s,0)) AS acquired", (lock_name,)
            )
            assert (await cur.fetchone())["acquired"]
            await second.rollback()
        finally:
            await first.close()
            await second.close()

    if sys.platform == "win32":
        asyncio.run(
            exercise(), loop_factory=lambda: asyncio.SelectorEventLoop(selectors.SelectSelector())
        )
    else:
        asyncio.run(exercise())
