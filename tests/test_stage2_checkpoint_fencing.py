"""Exercise native checkpoints and ownership fencing against local PostgreSQL."""

import asyncio
import os
import selectors
import sys
from typing import TypedDict
from uuid import uuid4

import pytest
from psycopg import Error as PsycopgError
from langgraph.graph import END, START, StateGraph
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from grp_app.tools.registry import ToolContext
from grp_app.db.repositories.routing import RoutingOutcome, RoutingPersistence
from grp_app.workers.checkpoints import CheckpointFactory, CheckpointOwnershipLost


class State(TypedDict):
    count: int


@pytest.mark.skipif(not os.getenv("GRP_STAGE2_TEST_PASSWORD"), reason="local DB test not enabled")
def test_native_checkpoint_is_scoped_and_fenced_on_takeover_and_connection_loss():
    async def exercise():
        pool = AsyncConnectionPool(
            conninfo="host=127.0.0.1 port=55435 dbname=grp_dev user=grp_app",
            kwargs={"password": os.environ["GRP_STAGE2_TEST_PASSWORD"], "row_factory": dict_row},
            min_size=1,
            max_size=4,
            open=False,
        )
        await pool.open()
        run_id, token, next_token = uuid4(), uuid4(), uuid4()
        user_id = ticket_id = None
        try:
            async with pool.connection() as conn:
                async with conn.transaction():
                    cursor = await conn.execute(
                        """INSERT INTO grp.users (user_type_id, first_name, is_active)
                           SELECT user_type_id,'Synthetic checkpoint',true FROM grp.user_type
                           WHERE type_code='CITIZEN' RETURNING user_id"""
                    )
                    user_id = (await cursor.fetchone())["user_id"]
                    cursor = await conn.execute(
                        """INSERT INTO grp.tickets (ticket_number,created_by_user_id)
                           VALUES (%s,%s) RETURNING ticket_id""",
                        ("FZ-" + uuid4().hex, user_id),
                    )
                    ticket_id = (await cursor.fetchone())["ticket_id"]
                    await conn.execute(
                        """INSERT INTO grp.ai_runs
                           (run_id,thread_id,ticket_id,status,lease_owner,lease_token,lease_until)
                           VALUES (%s,%s,%s,'RUNNING','test-old',%s,now()+interval '2 minutes')""",
                        (run_id, str(run_id), ticket_id, token),
                    )
            scope = ToolContext(run_id, ticket_id, "test-old", token)
            next_scope = ToolContext(run_id, ticket_id, "test-new", next_token)
            factory = CheckpointFactory(pool)
            graph_config = {"configurable": {"thread_id": str(run_id)}}
            builder = StateGraph(State)
            builder.add_node("increment", lambda state: {"count": state["count"] + 1})
            builder.add_edge(START, "increment")
            builder.add_edge("increment", END)
            async with factory.open(scope) as saver:
                graph = builder.compile(checkpointer=saver)
                assert await graph.ainvoke({"count": 0}, graph_config, durability="sync") == {
                    "count": 1
                }
                saved = await saver.aget_tuple(graph_config)
                assert saved is not None
                with pytest.raises(CheckpointOwnershipLost):
                    await saver.aget_tuple({"configurable": {"thread_id": str(uuid4())}})
                with pytest.raises(CheckpointOwnershipLost):
                    async with factory.open(scope):
                        pass
                async with pool.connection() as conn:
                    await conn.execute(
                        "UPDATE grp.ai_runs SET lease_until=clock_timestamp()+interval '0.5 seconds' WHERE run_id=%s",
                        (run_id,),
                    )
                entered = False
                with pytest.raises(CheckpointOwnershipLost):
                    async with saver._cursor() as cursor:
                        entered = True
                        await cursor.execute(
                            "UPDATE grp.tickets SET title='rollback probe' WHERE ticket_id=%s",
                            (ticket_id,),
                        )
                        await cursor.execute("SELECT pg_sleep(0.8)")
                assert entered
                async with pool.connection() as conn:
                    cursor = await conn.execute(
                        "SELECT title FROM grp.tickets WHERE ticket_id=%s", (ticket_id,)
                    )
                    assert (await cursor.fetchone())["title"] is None
                with pytest.raises(CheckpointOwnershipLost):
                    await saver.aput(saved.config, saved.checkpoint, saved.metadata, {})
                async with pool.connection() as conn:
                    await conn.execute(
                        """UPDATE grp.ai_runs SET lease_owner='test-new',lease_token=%s,
                           lease_until=now()+interval '2 minutes' WHERE run_id=%s""",
                        (next_token, run_id),
                    )
                with pytest.raises(CheckpointOwnershipLost):
                    await saver.aget_tuple(graph_config)
                with pytest.raises(CheckpointOwnershipLost):
                    await saver.aput(saved.config, saved.checkpoint, saved.metadata, {})
                with pytest.raises(CheckpointOwnershipLost):
                    async with factory.open(next_scope):
                        pass
            async with factory.open(next_scope) as saver:
                resumed = builder.compile(checkpointer=saver)
                assert (await resumed.aget_state(graph_config)).values == {"count": 1}
                old_backend_pid = saver.conn.info.backend_pid
                async with pool.connection() as conn:
                    cursor = await conn.execute(
                        "SELECT pg_terminate_backend(%s) AS terminated", (old_backend_pid,)
                    )
                    assert (await cursor.fetchone())["terminated"]
                async with factory.open(next_scope) as replacement:
                    with pytest.raises(PsycopgError):
                        await saver.aput(saved.config, saved.checkpoint, saved.metadata, {})
                    with pytest.raises(PsycopgError):
                        await RoutingPersistence(pool).persist(
                            next_scope,
                            RoutingOutcome(
                                operation_id=uuid4(),
                                unresolved_reason="LOCATION_UNRESOLVED",
                                rationale="Synthetic stale-connection test",
                            ),
                            uuid4(),
                            guard=saver,
                        )
                    assert (
                        await builder.compile(checkpointer=replacement).aget_state(graph_config)
                    ).values == {"count": 1}
        finally:
            async with pool.connection() as conn:
                async with conn.transaction():
                    for table in ("checkpoint_writes", "checkpoint_blobs", "checkpoints"):
                        await conn.execute(
                            f"DELETE FROM langgraph.{table} WHERE thread_id=%s", (str(run_id),)
                        )
                    await conn.execute("DELETE FROM grp.ai_runs WHERE run_id=%s", (run_id,))
                    if ticket_id is not None:
                        await conn.execute(
                            "DELETE FROM grp.tickets WHERE ticket_id=%s", (ticket_id,)
                        )
                    if user_id is not None:
                        await conn.execute("DELETE FROM grp.users WHERE user_id=%s", (user_id,))
            await pool.close()

    if sys.platform == "win32":
        asyncio.run(
            exercise(), loop_factory=lambda: asyncio.SelectorEventLoop(selectors.SelectSelector())
        )
    else:
        asyncio.run(exercise())
