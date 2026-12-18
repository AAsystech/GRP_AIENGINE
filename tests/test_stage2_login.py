import asyncio
import base64
import os
import selectors
import secrets
import sys
from contextlib import asynccontextmanager
from uuid import uuid4

import httpx
import psycopg
import pytest
from psycopg.rows import dict_row

from grp_app.auth.login import InvalidLogin, LoginService, normalize_contact
from grp_app.config import AppConfig
from grp_app.db.repositories.challenges import RateLimited, claim_verification, reserve_issue
from grp_app.main import app
from grp_app.identity_contracts import session_digest
from grp_app.providers.msg91 import AsyncMsg91, Msg91Error, Msg91Rejected, Msg91Uncertain


@pytest.mark.parametrize("contact", ["", "  "])
def test_empty_contact_is_rejected_before_provider_use(contact):
    with pytest.raises(InvalidLogin):
        normalize_contact(contact)


@pytest.mark.skipif(not os.getenv("GRP_STAGE2_TEST_PASSWORD"), reason="local DB test not enabled")
def test_uncertain_provider_verification_cannot_be_replayed(caplog):
    async def exercise():
        conn = await psycopg.AsyncConnection.connect(
            host="127.0.0.1",
            port=55435,
            dbname="grp_dev",
            user="grp_app",
            password=os.environ["GRP_STAGE2_TEST_PASSWORD"],
            row_factory=dict_row,
        )

        class Pool:
            @asynccontextmanager
            async def connection(self):
                yield conn

        class Provider:
            configured = True
            calls = 0

            async def send(self, contact):
                return "synthetic-provider-reference"

            async def verify(self, reference, otp, contact):
                self.calls += 1
                raise Msg91Uncertain("sanitized provider failure")

        def key(number):
            return base64.b64encode(bytes([number]) * 32).decode()

        config = AppConfig(
            _env_file=None,
            database_url="postgresql://grp_app:test@127.0.0.1:55435/grp_dev",
            identity_challenge_encryption_key=key(1),
            identity_binding_hmac_key=key(2),
            identity_session_hmac_key=key(3),
        )
        try:
            await conn.execute("BEGIN")
            phone = f"+1{uuid4().int % 10**10:010d}"
            cur = await conn.execute(
                """INSERT INTO grp.users (user_type_id,phone,first_name,is_active,is_verified)
                   SELECT user_type_id,%s,'Synthetic uncertain',true,true FROM grp.user_type
                   WHERE type_code='CITIZEN' RETURNING user_id""",
                (phone,),
            )
            user_id = (await cur.fetchone())["user_id"]
            provider = Provider()
            service = LoginService(Pool(), provider, config)
            challenge_id = await service.begin(phone, "synthetic-client")
            for _ in range(2):
                with pytest.raises(InvalidLogin):
                    await service.verify(challenge_id, phone, "123456")
            cur = await conn.execute(
                "SELECT status,attempt_count FROM grp.auth_challenges WHERE challenge_id=%s",
                (challenge_id,),
            )
            assert await cur.fetchone() == {"status": "UNCERTAIN", "attempt_count": 1}
            assert provider.calls == 1
            cur = await conn.execute(
                "SELECT count(*) AS count FROM grp.auth_sessions WHERE user_id=%s", (user_id,)
            )
            assert (await cur.fetchone())["count"] == 0
            cur = await conn.execute(
                """SELECT count(*) AS count FROM grp_audit.audit_events
                   WHERE action='LOGIN_VERIFY_FAILED' AND entity_id=%s""",
                (str(challenge_id),),
            )
            assert (await cur.fetchone())["count"] == 1

            class FailingProvider:
                configured = True

                async def send(self, contact):
                    raise Msg91Rejected(
                        {"message": "AuthenticationFailure private provider detail"}
                    )

            failed = await LoginService(Pool(), FailingProvider(), config).begin(
                phone, "synthetic-client"
            )
            cur = await conn.execute(
                "SELECT status FROM grp.auth_challenges WHERE challenge_id=%s", (failed,)
            )
            assert (await cur.fetchone())["status"] == "FAILED"
            cur = await conn.execute(
                """SELECT count(*) AS count FROM grp_audit.audit_events
                   WHERE action='IDENTITY_SEND_FAILED' AND entity_id=%s
                     AND actor_user_id=%s AND outcome='FAILURE'""",
                (str(failed), user_id),
            )
            assert (await cur.fetchone())["count"] == 1
            assert "operation=send category=authentication" in caplog.text
            assert f"correlation_id={failed}" in caplog.text
            assert all(
                value not in caplog.text
                for value in (
                    phone,
                    "123456",
                    "synthetic-provider-reference",
                    "private provider detail",
                )
            )
        finally:
            await conn.rollback()
            await conn.close()

    if sys.platform == "win32":
        asyncio.run(
            exercise(), loop_factory=lambda: asyncio.SelectorEventLoop(selectors.SelectSelector())
        )
    else:
        asyncio.run(exercise())


def test_msg91_checks_business_status_and_verified_identifier():
    async def exercise():
        calls = []

        def handler(request):
            calls.append(request.url.path)
            if request.url.path.endswith("sendOtp"):
                return httpx.Response(200, json={"type": "success", "message": "reference"})
            if request.url.path.endswith("verifyOtp"):
                return httpx.Response(200, json={"type": "success", "message": "temporary-token"})
            return httpx.Response(200, json={"type": "success", "message": "10000000000"})

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            provider = AsyncMsg91(client, "synthetic-key", "synthetic-widget")
            assert await provider.send("+10000000000") == "reference"
            await provider.verify("reference", "123456", "+10000000000")
            with pytest.raises(Msg91Error):
                await provider.verify("reference", "123456", "+10000000001")
        assert calls[:3] == [
            "/api/v5/widget/sendOtp",
            "/api/v5/widget/verifyOtp",
            "/api/v5/widget/verifyAccessToken",
        ]

        async with httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(
                    200, json={"type": "error", "message": "private provider detail"}
                )
            )
        ) as client:
            with pytest.raises(Msg91Error) as error:
                await AsyncMsg91(client, "synthetic-key", "synthetic-widget").send("+10000000000")
            assert "private provider detail" not in str(error.value)

    asyncio.run(exercise())


@pytest.mark.skipif(not os.getenv("GRP_STAGE2_TEST_PASSWORD"), reason="local DB test not enabled")
def test_serving_login_with_bound_challenge_and_rollback(caplog):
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
            verify_count = 0
            send_count = 0
            fail_next_send = False

            async def send(self, contact):
                self.send_count += 1
                if self.fail_next_send:
                    self.fail_next_send = False
                    raise Msg91Error("private provider detail")
                return "synthetic-provider-reference"

            async def verify(self, reference, otp, contact):
                self.verify_count += 1
                assert reference == "synthetic-provider-reference"
                if otp == "888888":
                    raise Msg91Uncertain("sanitized provider failure")
                if otp == "999999":
                    raise Msg91Error("private provider diagnostic")
                if otp != "123456":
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
            phone = f"+1{uuid4().int % 10**10:010d}"
            cursor = await conn.execute(
                """INSERT INTO grp.users (user_type_id,phone,first_name,is_active,is_verified)
                   SELECT user_type_id,%s,'Synthetic',true,true FROM grp.user_type
                   WHERE type_code='CITIZEN' RETURNING user_id""",
                (phone,),
            )
            user_id = (await cursor.fetchone())["user_id"]
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client:
                cur = await conn.execute(
                    "SELECT count(*) AS count FROM grp_audit.audit_events WHERE action='IDENTITY_INPUT_INVALID'"
                )
                before = (await cur.fetchone())["count"]
                invalid = await client.post(
                    "/api/v1/identity/login/verify",
                    json={
                        "challenge_id": "bad",
                        "contact": "synthetic@example.invalid",
                        "otp": "sensitive-code",
                    },
                )
                assert invalid.status_code == 422 and "sensitive-code" not in invalid.text
                cur = await conn.execute(
                    "SELECT count(*) AS count FROM grp_audit.audit_events WHERE action='IDENTITY_INPUT_INVALID'"
                )
                assert (await cur.fetchone())["count"] == before + 1
                started = await client.post(
                    "/api/v1/identity/login/challenges", json={"contact": phone}
                )
                assert started.status_code == 200
                challenge = started.json()["challenge_id"]
                cur = await conn.execute(
                    "SELECT provider_reference FROM grp.auth_challenges WHERE challenge_id=%s",
                    (challenge,),
                )
                assert (
                    "synthetic-provider-reference"
                    not in (await cur.fetchone())["provider_reference"]
                )
                timeout = await client.post(
                    "/api/v1/identity/login/verify",
                    json={"challenge_id": challenge, "contact": phone, "otp": "999999"},
                )
                assert timeout.status_code == 400
                assert all(value not in timeout.text for value in ("999999", phone, "private"))
                assert all(
                    value not in caplog.text
                    for value in ("999999", phone, "private provider diagnostic")
                )
                cur = await conn.execute(
                    "SELECT status,attempt_count FROM grp.auth_challenges WHERE challenge_id=%s",
                    (challenge,),
                )
                assert await cur.fetchone() == {"status": "PENDING", "attempt_count": 1}
                cur = await conn.execute(
                    "SELECT count(*) AS count FROM grp.auth_sessions WHERE user_id=%s", (user_id,)
                )
                assert (await cur.fetchone())["count"] == 0
                request = {"challenge_id": challenge, "contact": phone, "otp": "000000"}
                assert (
                    await client.post("/api/v1/identity/login/verify", json=request)
                ).status_code == 400
                request["otp"] = "123456"
                success = await client.post("/api/v1/identity/login/verify", json=request)
                assert success.status_code == 200 and success.json()["landing"] == "citizen"
                assert "httponly" in success.headers["set-cookie"].lower()
                assert (await client.get("/api/v1/identity/me")).status_code == 200
                assert (await client.get("/api/v1/identity/access")).json() == {
                    "roles": ["CITIZEN"],
                    "permissions": [],
                }
                assert (
                    await client.post("/api/v1/identity/login/verify", json=request)
                ).status_code == 400
                cur = await conn.execute(
                    "SELECT attempt_count,status FROM grp.auth_challenges WHERE challenge_id=%s",
                    (challenge,),
                )
                assert await cur.fetchone() == {"attempt_count": 3, "status": "CONSUMED"}
                cur = await conn.execute(
                    "SELECT count(*) AS count FROM grp.auth_sessions WHERE user_id=%s", (user_id,)
                )
                assert (await cur.fetchone())["count"] == 1
                second = await client.post(
                    "/api/v1/identity/login/challenges", json={"contact": phone}
                )
                second_request = {
                    "challenge_id": second.json()["challenge_id"],
                    "contact": phone,
                    "otp": "000000",
                }
                for _ in range(6):
                    assert (
                        await client.post("/api/v1/identity/login/verify", json=second_request)
                    ).status_code == 400
                assert app.state.msg91.verify_count == 8
                cur = await conn.execute(
                    "SELECT status,attempt_count FROM grp.auth_challenges WHERE challenge_id=%s",
                    (second_request["challenge_id"],),
                )
                assert await cur.fetchone() == {"status": "EXHAUSTED", "attempt_count": 5}
                cur = await conn.execute(
                    "SELECT count(*) AS count FROM grp_audit.audit_events WHERE actor_user_id=%s AND action='LOGIN_VERIFY_FAILED'",
                    (user_id,),
                )
                assert (await cur.fetchone())["count"] == 7
                for _ in range(3):
                    assert (
                        await client.post(
                            "/api/v1/identity/login/challenges", json={"contact": phone}
                        )
                    ).status_code == 200
                assert (
                    await client.post("/api/v1/identity/login/challenges", json={"contact": phone})
                ).status_code == 429
                email = f"citizen-{uuid4().hex}@example.invalid"
                await conn.execute(
                    "UPDATE grp.users SET email=%s WHERE user_id=%s", (email, user_id)
                )
                assert (await client.get("/api/v1/identity/me")).json()["email_verified"] is False
                sent_before = app.state.msg91.send_count
                unverified = await client.post(
                    "/api/v1/identity/login/challenges", json={"contact": email}
                )
                assert unverified.status_code == 200 and app.state.msg91.send_count == sent_before
                app.state.msg91.fail_next_send = True
                failed_link = await client.post("/api/v1/identity/email/challenges")
                assert failed_link.status_code == 503 and "private" not in failed_link.text
                cur = await conn.execute(
                    """SELECT count(*) AS count FROM grp.auth_challenges c
                       JOIN grp_audit.audit_events a ON a.entity_id=c.challenge_id::text
                       WHERE c.user_id=%s AND c.purpose='LINK' AND c.status='FAILED'
                         AND a.action='IDENTITY_SEND_FAILED' AND a.outcome='FAILURE'""",
                    (user_id,),
                )
                assert (await cur.fetchone())["count"] == 1
                uncertain_link = await client.post("/api/v1/identity/email/challenges")
                uncertain_request = {
                    "challenge_id": uncertain_link.json()["challenge_id"],
                    "otp": "888888",
                }
                assert (
                    await client.post("/api/v1/identity/email/verify", json=uncertain_request)
                ).status_code == 400
                uncertain_request["otp"] = "123456"
                assert (
                    await client.post("/api/v1/identity/email/verify", json=uncertain_request)
                ).status_code == 400
                cur = await conn.execute(
                    "SELECT status FROM grp.auth_challenges WHERE challenge_id=%s",
                    (uncertain_request["challenge_id"],),
                )
                assert (await cur.fetchone())["status"] == "UNCERTAIN"
                link = await client.post("/api/v1/identity/email/challenges")
                assert link.status_code == 200
                alternate_token = secrets.token_urlsafe(32)
                alternate_digest = session_digest(alternate_token, bytes([3]) * 32)
                await conn.execute(
                    """INSERT INTO grp.auth_sessions (session_id,user_id,token_digest,authentication_method,created_at,expires_at)
                       VALUES (%s,%s,%s,'OTP',now(),now()+interval '1 hour')""",
                    (uuid4(), user_id, alternate_digest),
                )
                async with httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=app),
                    base_url="http://test",
                    cookies={"grp_session": alternate_token},
                ) as alternate:
                    assert (
                        await alternate.post(
                            "/api/v1/identity/email/verify",
                            json={"challenge_id": link.json()["challenge_id"], "otp": "123456"},
                        )
                    ).status_code == 400
                verify_link = {"challenge_id": link.json()["challenge_id"], "otp": "123456"}
                assert (
                    await client.post("/api/v1/identity/email/verify", json=verify_link)
                ).status_code == 200
                assert (
                    await client.post("/api/v1/identity/email/verify", json=verify_link)
                ).status_code == 400
                assert (await client.get("/api/v1/identity/me")).json()["email_verified"] is True
                email_login = await client.post(
                    "/api/v1/identity/login/challenges", json={"contact": email}
                )
                assert email_login.status_code == 200
                assert (
                    await client.post(
                        "/api/v1/identity/login/verify",
                        json={
                            "challenge_id": email_login.json()["challenge_id"],
                            "contact": email,
                            "otp": "123456",
                        },
                    )
                ).status_code == 200
                await conn.execute(
                    "UPDATE grp.users SET email=%s WHERE user_id=%s",
                    (f"new-{uuid4().hex}@example.invalid", user_id),
                )
                assert (await client.get("/api/v1/identity/me")).json()["email_verified"] is False
                unknown = f"unknown-{uuid4().hex}@example.invalid"
                sent_before = app.state.msg91.send_count
                dummy = await client.post(
                    "/api/v1/identity/login/challenges", json={"contact": unknown}
                )
                assert dummy.status_code == 200 and app.state.msg91.send_count == sent_before
                assert (
                    await client.post(
                        "/api/v1/identity/login/verify",
                        json={
                            "challenge_id": dummy.json()["challenge_id"],
                            "contact": unknown,
                            "otp": "123456",
                        },
                    )
                ).status_code == 400
                official_email = f"official-{uuid4().hex}@example.invalid"
                official_phone = f"+1{uuid4().int % 10**10:010d}"
                await conn.execute(
                    """INSERT INTO grp.users (user_type_id,role_id,department_id,email,phone,
                                               is_active,is_verified,employment_status)
                       SELECT u.user_type_id,u.role_id,u.department_id,%s,%s,true,true,'ACTIVE'
                       FROM grp.users u JOIN grp.user_type t ON t.user_type_id=u.user_type_id
                       WHERE t.type_code='GOVT_EMP' AND u.is_active IS TRUE LIMIT 1""",
                    (official_email, official_phone),
                )
                sent_before = app.state.msg91.send_count
                personal = await client.post(
                    "/api/v1/identity/login/challenges", json={"contact": official_phone}
                )
                assert personal.status_code == 200 and app.state.msg91.send_count == sent_before
                official = await client.post(
                    "/api/v1/identity/login/challenges", json={"contact": official_email}
                )
                assert official.status_code == 200 and app.state.msg91.send_count == sent_before + 1
                result = await client.post(
                    "/api/v1/identity/login/verify",
                    json={
                        "challenge_id": official.json()["challenge_id"],
                        "contact": official_email,
                        "otp": "123456",
                    },
                )
                assert result.status_code == 200 and result.json()["landing"] == "officer"
                access = await client.get("/api/v1/identity/access")
                assert access.status_code == 200 and "GOVT_EMP" in access.json()["roles"]
                await conn.execute(
                    "UPDATE grp.users SET email=%s WHERE user_id=%s", (official_email, user_id)
                )
                sent_before = app.state.msg91.send_count
                ambiguous = await client.post(
                    "/api/v1/identity/login/challenges", json={"contact": official_email}
                )
                assert ambiguous.status_code == 200 and app.state.msg91.send_count == sent_before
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
def test_concurrent_issue_limit_is_atomic():
    async def exercise():
        contact_digest, ip_digest = os.urandom(32), os.urandom(32)
        created = []

        async def attempt():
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
            try:
                async with conn.transaction():
                    markers = await reserve_issue(conn, contact_digest, ip_digest)
                    created.extend(markers)
                return True
            except RateLimited:
                return False
            finally:
                await conn.close()

        try:
            for _ in range(4):
                assert await attempt()
            outcomes = await asyncio.gather(attempt(), attempt())
            assert sorted(outcomes) == [False, True]
        finally:
            if created:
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
                    pytest.fail("Unable to clean local synthetic rate markers", pytrace=False)
                try:
                    async with conn.transaction():
                        await conn.execute(
                            "DELETE FROM grp.auth_challenges WHERE challenge_id = ANY(%s) AND status='RATE'",
                            (created,),
                        )
                finally:
                    await conn.close()

    if sys.platform == "win32":
        asyncio.run(
            exercise(), loop_factory=lambda: asyncio.SelectorEventLoop(selectors.SelectSelector())
        )
    else:
        asyncio.run(exercise())


@pytest.mark.skipif(not os.getenv("GRP_STAGE2_TEST_PASSWORD"), reason="local DB test not enabled")
def test_concurrent_verification_claim_and_expiry():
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
        active, expired = uuid4(), uuid4()
        connection = await connect()
        try:
            async with connection.transaction():
                await connection.execute(
                    """INSERT INTO grp.auth_challenges
                       (challenge_id,purpose,status,attempt_count,provider_reference,created_at,expires_at)
                       VALUES (%s,'LOGIN','PENDING',0,'synthetic',now(),now()+interval '1 minute'),
                              (%s,'LOGIN','PENDING',0,'synthetic',now()-interval '2 hours',now()-interval '1 hour')""",
                    (active, expired),
                )

            async def claim(challenge_id):
                local = await connect()
                try:
                    async with local.transaction():
                        return await claim_verification(local, challenge_id)
                finally:
                    await local.close()

            results = await asyncio.gather(claim(active), claim(active))
            assert sum(result is not None for result in results) == 1
            assert await claim(expired) is None
        finally:
            async with connection.transaction():
                await connection.execute(
                    "DELETE FROM grp.auth_challenges WHERE challenge_id=ANY(%s) AND provider_reference='synthetic'",
                    ([active, expired],),
                )
            await connection.close()

    if sys.platform == "win32":
        asyncio.run(
            exercise(), loop_factory=lambda: asyncio.SelectorEventLoop(selectors.SelectSelector())
        )
    else:
        asyncio.run(exercise())
