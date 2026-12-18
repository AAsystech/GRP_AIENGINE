"""Concurrency and lease transitions on synthetic local PostgreSQL records."""

import asyncio
import os
import selectors
import sys
from typing import TypedDict
from uuid import uuid4

import pytest
from langgraph.graph import END, START, StateGraph
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from grp_app.db.repositories import ai_runs
from grp_app.tools.registry import ToolContext
from grp_app.workers.checkpoints import CheckpointFactory
from grp_app.workers.runtime import IntegratedWorker


class State(TypedDict):
    count: int


@pytest.mark.skipif(not os.getenv("GRP_STAGE2_TEST_PASSWORD"), reason="local DB test not enabled")
def test_atomic_claim_retry_expiry_and_exhaustion():
    async def exercise():
        pool = AsyncConnectionPool(
            conninfo="host=127.0.0.1 port=55435 dbname=grp_dev user=grp_app",
            kwargs={"password": os.environ["GRP_STAGE2_TEST_PASSWORD"], "row_factory": dict_row},
            min_size=1,
            max_size=4,
            open=False,
        )
        await pool.open()
        run_id, user_id, ticket_id = uuid4(), None, None
        try:
            async with pool.connection() as conn:
                async with conn.transaction():
                    cur = await conn.execute(
                        """INSERT INTO grp.users (user_type_id,first_name,is_active)
                           SELECT user_type_id,'Synthetic queue',true FROM grp.user_type
                           WHERE type_code='CITIZEN' RETURNING user_id"""
                    )
                    user_id = (await cur.fetchone())["user_id"]
                    cur = await conn.execute(
                        "INSERT INTO grp.tickets (ticket_number,created_by_user_id) VALUES (%s,%s) RETURNING ticket_id",
                        ("FZ-" + uuid4().hex, user_id),
                    )
                    ticket_id = (await cur.fetchone())["ticket_id"]
                    await conn.execute(
                        """INSERT INTO grp.ai_runs (run_id,thread_id,ticket_id,workflow_name,status,attempt_count,created_at)
                           VALUES (%s,%s,%s,'grievance','PENDING',0,clock_timestamp())""",
                        (run_id, str(run_id), ticket_id),
                    )
                    await conn.execute(
                        """INSERT INTO grp.ai_agent_executions
                           (execution_id,run_id,agent_name,agent_version,operation_name,status,started_at)
                           VALUES (%s,%s,'supervisor','test','investigate','RUNNING',clock_timestamp())""",
                        (uuid4(), run_id),
                    )
            results = await asyncio.gather(
                ai_runs.claim(pool, "one", only_run_id=run_id),
                ai_runs.claim(pool, "two", only_run_id=run_id),
            )
            assert sum(item is not None for item in results) == 1
            first = next(item for item in results if item is not None)
            assert first.attempt == 1 and await ai_runs.renew(pool, first.scope)
            stale = ToolContext(run_id, ticket_id, first.scope.lease_owner, uuid4())
            assert not await ai_runs.renew(pool, stale)
            assert await ai_runs.finish(pool, first, outcome="retry")
            async with pool.connection() as conn:
                cur = await conn.execute(
                    "SELECT status FROM grp.ai_agent_executions WHERE run_id=%s", (run_id,)
                )
                assert (await cur.fetchone())["status"] == "RUNNING"
            assert await ai_runs.claim(pool, "two", only_run_id=run_id) is None
            async with pool.connection() as conn:
                await conn.execute(
                    "UPDATE grp.ai_runs SET next_retry_at=clock_timestamp()-interval '1 second' WHERE run_id=%s",
                    (run_id,),
                )
            second = await ai_runs.claim(pool, "two", only_run_id=run_id)
            assert second is not None and second.attempt == 2
            assert not await ai_runs.finish(pool, first, outcome="retry")
            async with pool.connection() as conn:
                await conn.execute(
                    "UPDATE grp.ai_runs SET lease_until=clock_timestamp()-interval '1 second' WHERE run_id=%s",
                    (run_id,),
                )
            third = await ai_runs.claim(pool, "three", only_run_id=run_id)
            assert third is not None and third.attempt == 3
            assert not await ai_runs.renew(pool, second.scope)
            async with pool.connection() as conn:
                await conn.execute(
                    "UPDATE grp.ai_runs SET lease_until=clock_timestamp()-interval '1 second' WHERE run_id=%s",
                    (run_id,),
                )
            assert await ai_runs.fail_exhausted(pool, only_run_id=run_id) == 1
            assert await ai_runs.claim(pool, "four", only_run_id=run_id) is None
            async with pool.connection() as conn:
                cur = await conn.execute(
                    "SELECT status,lease_owner FROM grp.ai_runs WHERE run_id=%s", (run_id,)
                )
                assert await cur.fetchone() == {"status": "FAILED", "lease_owner": None}
                cur = await conn.execute(
                    "SELECT status FROM grp.ai_agent_executions WHERE run_id=%s", (run_id,)
                )
                assert (await cur.fetchone())["status"] == "FAILED"
                await conn.execute(
                    """UPDATE grp.ai_runs SET status='PENDING',attempt_count=0,completed_at=NULL
                       WHERE run_id=%s""",
                    (run_id,),
                )
                await conn.execute(
                    "UPDATE grp.ai_agent_executions SET status='RUNNING',completed_at=NULL WHERE run_id=%s",
                    (run_id,),
                )

            selected = False

            async def selector():
                nonlocal selected
                if selected:
                    return None
                selected = True
                return run_id

            async def injected_executor(scope, saver):
                builder = StateGraph(State)
                builder.add_node("increment", lambda state: {"count": state["count"] + 1})
                builder.add_edge(START, "increment")
                builder.add_edge("increment", END)
                assert await builder.compile(checkpointer=saver).ainvoke(
                    {"count": 0},
                    {"configurable": {"thread_id": str(scope.run_id)}},
                    durability="sync",
                ) == {"count": 1}
                # A model-like return is deliberately not a committed outcome.
                return "completed"

            worker = IntegratedWorker(pool, CheckpointFactory(pool), injected_executor, selector)
            worker.start()
            try:

                async def await_terminal():
                    while True:
                        async with pool.connection() as conn:
                            cur = await conn.execute(
                                "SELECT status FROM grp.ai_runs WHERE run_id=%s", (run_id,)
                            )
                            if (await cur.fetchone())["status"] == "FAILED":
                                return
                        await asyncio.sleep(0.05)

                await asyncio.wait_for(await_terminal(), timeout=10)
            finally:
                await worker.stop()

            async with pool.connection() as conn:
                cur = await conn.execute(
                    "SELECT status FROM grp.ai_agent_executions WHERE run_id=%s", (run_id,)
                )
                assert (await cur.fetchone())["status"] == "FAILED"
                await conn.execute(
                    """UPDATE grp.ai_runs SET status='PENDING',attempt_count=0,completed_at=NULL
                       WHERE run_id=%s""",
                    (run_id,),
                )
            selected = False
            interrupted = asyncio.Event()

            async def interrupted_executor(scope, saver):
                await injected_executor(scope, saver)
                interrupted.set()
                await asyncio.Event().wait()

            worker = IntegratedWorker(pool, CheckpointFactory(pool), interrupted_executor, selector)
            worker.start()
            try:
                await asyncio.wait_for(interrupted.wait(), timeout=10)
            finally:
                await worker.stop()
            assert await ai_runs.claim(pool, "premature", only_run_id=run_id) is None
            async with pool.connection() as conn:
                await conn.execute(
                    "UPDATE grp.ai_runs SET lease_until=clock_timestamp()-interval '1 second' WHERE run_id=%s",
                    (run_id,),
                )
            selected = False
            recovered = asyncio.Event()

            async def resumed_executor(scope, saver):
                builder = StateGraph(State)
                builder.add_node("increment", lambda state: {"count": state["count"] + 1})
                builder.add_edge(START, "increment")
                builder.add_edge("increment", END)
                snapshot = await builder.compile(checkpointer=saver).aget_state(
                    {"configurable": {"thread_id": str(scope.run_id)}}
                )
                assert snapshot.values == {"count": 1}
                recovered.set()
                return "completed"

            worker = IntegratedWorker(pool, CheckpointFactory(pool), resumed_executor, selector)
            worker.start()
            try:
                await asyncio.wait_for(recovered.wait(), timeout=10)
                await asyncio.wait_for(await_terminal(), timeout=10)
            finally:
                await worker.stop()
            async with pool.connection() as conn:
                cur = await conn.execute(
                    "SELECT status,attempt_count FROM grp.ai_runs WHERE run_id=%s", (run_id,)
                )
                assert await cur.fetchone() == {"status": "FAILED", "attempt_count": 2}
        finally:
            async with pool.connection() as conn:
                async with conn.transaction():
                    for table in ("checkpoint_writes", "checkpoint_blobs", "checkpoints"):
                        await conn.execute(
                            f"DELETE FROM langgraph.{table} WHERE thread_id=%s", (str(run_id),)
                        )
                    await conn.execute(
                        "DELETE FROM grp.ai_agent_executions WHERE run_id=%s", (run_id,)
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
