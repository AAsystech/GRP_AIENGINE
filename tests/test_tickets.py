import asyncio
import hashlib
import os
import selectors
import sys
from typing import TypedDict
from uuid import uuid4

import psycopg
import pytest
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, START, StateGraph
from psycopg.rows import dict_row

from grp_app.db.connection import validate_database_url
from grp_app.db.repositories.geography import ancestors, search_locations
from grp_app.db.repositories.identity import citizen_profile, update_profile
from grp_app.db.repositories.tickets import IdempotencyConflict, register_text


class CheckpointState(TypedDict):
    count: int


@pytest.mark.parametrize(
    "url",
    [
        "postgresql://grp_app:secret@example.com:55435/grp_dev",
        "postgresql://grp_migration:secret@127.0.0.1:55435/grp_dev",
        "postgresql://grp_app:secret@127.0.0.1:5432/grp_dev",
        "postgresql://grp_app:secret@127.0.0.1:55435/grp_dev?host=example.com",
    ],
)
def test_database_target_rejects_unsafe_urls(url):
    with pytest.raises(ValueError):
        validate_database_url(url)


@pytest.mark.skipif(
    not os.environ.get("GRP_STAGE2_TEST_PASSWORD"), reason="local DB test not enabled"
)
def test_real_registration_is_atomic_and_idempotent():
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
        try:
            cur = await conn.execute(
                """SELECT has_table_privilege(current_user,'grp_audit.audit_events','INSERT') AS can_insert,
                          has_table_privilege(current_user,'grp_audit.audit_events','UPDATE') AS can_update,
                          has_table_privilege(current_user,'grp_audit.audit_events','DELETE') AS can_delete"""
            )
            assert await cur.fetchone() == {
                "can_insert": True,
                "can_update": False,
                "can_delete": False,
            }
            # Everything, including the synthetic citizen, is rolled back.
            cur = await conn.execute(
                """INSERT INTO grp.users (user_type_id, first_name, is_active)
                   SELECT user_type_id, 'Synthetic', true FROM grp.user_type
                   WHERE type_code = 'CITIZEN' RETURNING user_id"""
            )
            citizen = (await cur.fetchone())["user_id"]
            await update_profile(
                conn,
                citizen,
                {
                    "first_name": "Synthetic",
                    "last_name": "Citizen",
                    "address_line1": "Synthetic address",
                    "address_line2": None,
                    "postal_code": "000000",
                    "language": "te",
                },
            )
            assert (await citizen_profile(conn, citizen))["preferred_language"] == "te"
            cur = await conn.execute(
                "SELECT count(*) AS count FROM grp_audit.audit_events WHERE actor_user_id=%s",
                (citizen,),
            )
            assert (await cur.fetchone())["count"] == 1
            key = uuid4()
            digest = hashlib.sha256(b"synthetic request").digest()
            args = dict(
                user_id=citizen,
                idempotency_key=key,
                request_digest=digest,
                description="Synthetic pothole report",
                language="en",
                source_channel="WEB",
            )
            first = await register_text(conn, **args)
            retry = await register_text(conn, **args)
            assert first.created and not retry.created and first.ticket_id == retry.ticket_id
            with pytest.raises(IdempotencyConflict):
                await register_text(conn, **(args | {"request_digest": b"x" * 32}))
            cur = await conn.execute(
                """SELECT (SELECT count(*) FROM grp.ticket_activity WHERE ticket_id = %s) AS activities,
                          (SELECT count(*) FROM grp.ai_runs WHERE ticket_id = %s) AS runs""",
                (first.ticket_id, first.ticket_id),
            )
            assert await cur.fetchone() == {"activities": 1, "runs": 1}
            cur = await conn.execute(
                """SELECT org_unit_id, org_name FROM grp.org_units
                   WHERE is_active IS TRUE AND parent_org_unit_id IS NULL LIMIT 1"""
            )
            root = await cur.fetchone()
            matches = await search_locations(conn, root["org_name"])
            assert any(row["org_unit_id"] == root["org_unit_id"] for row in matches)
            hierarchy = await ancestors(conn, root["org_unit_id"])
            assert hierarchy[0]["org_unit_id"] == root["org_unit_id"]
            await conn.execute("SET LOCAL search_path TO langgraph")
            saver = AsyncPostgresSaver(conn, serde=JsonPlusSerializer(allowed_msgpack_modules=[]))
            builder = StateGraph(CheckpointState)
            builder.add_node("increment", lambda state: {"count": state["count"] + 1})
            builder.add_edge(START, "increment")
            builder.add_edge("increment", END)
            graph = builder.compile(checkpointer=saver)
            graph_config = {"configurable": {"thread_id": str(uuid4())}}
            assert await graph.ainvoke({"count": 0}, graph_config, durability="sync") == {
                "count": 1
            }
            assert (await graph.aget_state(graph_config)).values == {"count": 1}
        finally:
            await conn.rollback()
            await conn.close()

    if sys.platform == "win32":
        asyncio.run(
            exercise(), loop_factory=lambda: asyncio.SelectorEventLoop(selectors.SelectSelector())
        )
    else:
        asyncio.run(exercise())
