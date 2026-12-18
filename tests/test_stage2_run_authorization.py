import asyncio
import hashlib
import os
import selectors
import sys
from contextlib import asynccontextmanager
from uuid import uuid4

import psycopg
import pytest
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from grp_app.db.repositories.tickets import register_text
from grp_app.providers.openrouter import SYNTHETIC_TEXT, SyntheticFixturePolicy
from grp_app.runtime.authorization import SyntheticRunSelector


@pytest.mark.skipif(not os.getenv("GRP_STAGE2_TEST_PASSWORD"), reason="local DB test not enabled")
def test_only_signed_exact_synthetic_runs_are_selected():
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

        try:
            cur = await conn.execute(
                """INSERT INTO grp.users (user_type_id,first_name,is_active)
                   SELECT user_type_id,'Synthetic selector',true FROM grp.user_type
                   WHERE type_code='CITIZEN' RETURNING user_id"""
            )
            user_id = (await cur.fetchone())["user_id"]
            ticket = await register_text(
                conn,
                user_id=user_id,
                idempotency_key=uuid4(),
                request_digest=hashlib.sha256(b"selector fixture").digest(),
                description=SYNTHETIC_TEXT["water_en"],
                language="en",
                source_channel="WEB",
            )
            cur = await conn.execute(
                "SELECT run_id FROM grp.ai_runs WHERE ticket_id=%s", (ticket.ticket_id,)
            )
            run_id = (await cur.fetchone())["run_id"]
            policy = SyntheticFixturePolicy(bytes([9]) * 32)
            selector = SyntheticRunSelector(Pool(), policy)
            assert await selector(only_run_id=run_id) is None
            marker = {
                "fixture_id": "water_en",
                "signature": policy.issue_marker(run_id, ticket.ticket_id, user_id, "water_en"),
            }
            await conn.execute(
                "UPDATE grp.ai_runs SET input_data=%s WHERE run_id=%s",
                (Jsonb({"synthetic_fixture": marker}), run_id),
            )
            assert await selector(only_run_id=run_id) == run_id
            await conn.execute(
                "UPDATE grp.tickets SET raw_text='different content' WHERE ticket_id=%s",
                (ticket.ticket_id,),
            )
            assert await selector(only_run_id=run_id) is None
            await conn.execute(
                "UPDATE grp.tickets SET raw_text=%s WHERE ticket_id=%s",
                (SYNTHETIC_TEXT["water_en"], ticket.ticket_id),
            )
            marker["signature"] = "0" * 64
            await conn.execute(
                "UPDATE grp.ai_runs SET input_data=%s WHERE run_id=%s",
                (Jsonb({"synthetic_fixture": marker}), run_id),
            )
            assert await selector(only_run_id=run_id) is None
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
def test_invalid_marker_page_does_not_starve_later_authorized_run():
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

        try:
            cur = await conn.execute(
                """INSERT INTO grp.users (user_type_id,first_name,is_active)
                   SELECT user_type_id,'Synthetic selector paging',true FROM grp.user_type
                   WHERE type_code='CITIZEN' RETURNING user_id"""
            )
            user_id = (await cur.fetchone())["user_id"]
            ticket = await register_text(
                conn,
                user_id=user_id,
                idempotency_key=uuid4(),
                request_digest=hashlib.sha256(b"selector paging fixture").digest(),
                description=SYNTHETIC_TEXT["water_en"],
                language="en",
                source_channel="WEB",
            )
            bad_marker = Jsonb(
                {"synthetic_fixture": {"fixture_id": "water_en", "signature": "0" * 64}}
            )
            await conn.execute(
                "UPDATE grp.ai_runs SET input_data=%s,created_at='1900-01-01' WHERE ticket_id=%s",
                (bad_marker, ticket.ticket_id),
            )
            bad_ids = [uuid4() for _ in range(100)]
            async with conn.cursor() as cur:
                await cur.executemany(
                    """INSERT INTO grp.ai_runs
                       (run_id,thread_id,ticket_id,initiated_by_user_id,workflow_name,
                        trigger_type,status,attempt_count,created_at,updated_at,input_data)
                       VALUES (%s,%s,%s,%s,'grievance','SUBMISSION','PENDING',0,
                               '1900-01-01',now(),%s)""",
                    [
                        (run_id, str(run_id), ticket.ticket_id, user_id, bad_marker)
                        for run_id in bad_ids
                    ],
                )
            valid_id = uuid4()
            policy = SyntheticFixturePolicy(bytes([9]) * 32)
            marker = Jsonb(
                {
                    "synthetic_fixture": {
                        "fixture_id": "water_en",
                        "signature": policy.issue_marker(
                            valid_id, ticket.ticket_id, user_id, "water_en"
                        ),
                    }
                }
            )
            await conn.execute(
                """INSERT INTO grp.ai_runs
                   (run_id,thread_id,ticket_id,initiated_by_user_id,workflow_name,
                    trigger_type,status,attempt_count,created_at,updated_at,input_data)
                   VALUES (%s,%s,%s,%s,'grievance','SUBMISSION','PENDING',0,
                           '1901-01-01',now(),%s)""",
                (valid_id, str(valid_id), ticket.ticket_id, user_id, marker),
            )
            selector = SyntheticRunSelector(Pool(), policy)
            assert await selector() is None
            assert await selector(only_run_id=valid_id) == valid_id
            assert await selector() == valid_id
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
def test_citizen_consent_selects_arbitrary_content_without_fixture_markers():
    from grp_app.db.repositories.tickets import register_submission
    from grp_app.runtime.authorization import GrievanceRunSelector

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

        try:
            cur = await conn.execute(
                """INSERT INTO grp.users (user_type_id,first_name,is_active)
                   SELECT user_type_id,'Consent test',true FROM grp.user_type
                   WHERE type_code='CITIZEN' RETURNING user_id"""
            )
            user_id = (await cur.fetchone())["user_id"]
            selector = GrievanceRunSelector(Pool())
            for consent in (False, True):
                ticket = await register_submission(
                    conn,
                    user_id=user_id,
                    idempotency_key=uuid4(),
                    request_digest=hashlib.sha256(uuid4().bytes).digest(),
                    description="A newly invented fictional lamp is broken near a market.",
                    language="en",
                    source_channel="WEB",
                    input_mode="TEXT",
                    audio=None,
                    evidence=None,
                    external_ai_consent=consent,
                )
                cur = await conn.execute(
                    "SELECT run_id,input_data FROM grp.ai_runs WHERE ticket_id=%s",
                    (ticket.ticket_id,),
                )
                row = await cur.fetchone()
                assert row["input_data"] == {"external_ai_consent": consent}
                assert (await selector(only_run_id=row["run_id"])) == (
                    row["run_id"] if consent else None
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
