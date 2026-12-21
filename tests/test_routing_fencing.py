import asyncio
import os
import selectors
import sys
from uuid import uuid4, uuid5

import pytest
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from grp_app.db.repositories.routing import RoutingConflict, RoutingOutcome, RoutingPersistence
from grp_app.tools.registry import ToolContext


async def insert_executions(conn, run_id, execution_id):
    parent_id = uuid5(run_id, "supervisor-root")
    await conn.execute(
        "INSERT INTO grp.ai_agent_executions (execution_id,run_id,agent_name,status) VALUES (%s,%s,'supervisor','RUNNING')",
        (parent_id, run_id),
    )
    await conn.execute(
        "INSERT INTO grp.ai_agent_executions (execution_id,run_id,parent_execution_id,agent_name,status) VALUES (%s,%s,%s,'routing_assignment','COMPLETED')",
        (execution_id, run_id, parent_id),
    )


@pytest.mark.skipif(not os.getenv("GRP_STAGE2_TEST_PASSWORD"), reason="local DB test not enabled")
def test_expired_lease_rolls_back_delayed_assignment_transaction():
    async def exercise():
        pool = AsyncConnectionPool(
            conninfo="host=127.0.0.1 port=55435 dbname=grp_dev user=grp_app",
            kwargs={"password": os.environ["GRP_STAGE2_TEST_PASSWORD"], "row_factory": dict_row},
            min_size=1,
            max_size=4,
            open=False,
        )
        await pool.open()
        run_id, token, execution_id = uuid4(), uuid4(), uuid4()
        user_id = ticket_id = None
        try:
            async with pool.connection() as conn:
                async with conn.transaction():
                    cur = await conn.execute(
                        """SELECT u.user_id,u.department_id,u.org_unit_id FROM grp.users u
                           JOIN grp.user_type t ON t.user_type_id=u.user_type_id
                           JOIN grp.roles r ON r.role_id=u.role_id JOIN grp.departments d ON d.department_id=u.department_id
                           JOIN grp.org_units g ON g.org_unit_id=u.org_unit_id
                           WHERE t.type_code='GOVT_EMP' AND t.is_active AND u.is_active AND u.is_verified
                             AND u.employment_status='ACTIVE' AND u.availability_status='AVAILABLE'
                             AND r.is_active AND d.is_active AND g.is_active LIMIT 1"""
                    )
                    employee = await cur.fetchone()
                    assert employee is not None
                    cur = await conn.execute(
                        """INSERT INTO grp.users (user_type_id,first_name,is_active)
                           SELECT user_type_id,'Synthetic fence',true FROM grp.user_type
                           WHERE type_code='CITIZEN' RETURNING user_id"""
                    )
                    user_id = (await cur.fetchone())["user_id"]
                    cur = await conn.execute(
                        """INSERT INTO grp.tickets (ticket_number,created_by_user_id,current_status,routing_status)
                           VALUES (%s,%s,'OPEN','PENDING') RETURNING ticket_id""",
                        ("FZ-" + uuid4().hex, user_id),
                    )
                    ticket_id = (await cur.fetchone())["ticket_id"]
                    await conn.execute(
                        """INSERT INTO grp.ai_runs (run_id,thread_id,ticket_id,status,lease_owner,lease_token,lease_until)
                           VALUES (%s,%s,%s,'RUNNING','test',%s,clock_timestamp()+interval '1.5 seconds')""",
                        (run_id, str(run_id), ticket_id, token),
                    )
                    await insert_executions(conn, run_id, execution_id)
            scope = ToolContext(run_id, ticket_id, "test", token)
            outcome = RoutingOutcome(
                operation_id=uuid4(),
                location_id=employee["org_unit_id"],
                department_id=employee["department_id"],
                employee_id=employee["user_id"],
                rationale="Synthetic fenced assignment",
            )
            async with pool.connection() as blocker:
                async with blocker.transaction():
                    await blocker.execute(
                        "SELECT 1 FROM grp.tickets WHERE ticket_id=%s FOR UPDATE", (ticket_id,)
                    )
                    task = asyncio.create_task(
                        RoutingPersistence(pool).persist(scope, outcome, execution_id)
                    )
                    await asyncio.sleep(0.2)
                    assert not task.done()
                    await asyncio.sleep(1.6)
                with pytest.raises(RoutingConflict):
                    await asyncio.wait_for(task, timeout=5)
            async with pool.connection() as conn:
                cur = await conn.execute(
                    """SELECT (SELECT count(*) FROM grp.ticket_assignments WHERE ticket_id=%s) AS assignments,
                              (SELECT count(*) FROM grp.ticket_activity WHERE ticket_id=%s) AS activities,
                              (SELECT count(*) FROM grp_audit.audit_events WHERE entity_type='TICKET' AND entity_id=%s) AS audits,
                              (SELECT status FROM grp.ai_runs WHERE run_id=%s) AS status""",
                    (ticket_id, ticket_id, str(ticket_id), run_id),
                )
                assert await cur.fetchone() == {
                    "assignments": 0,
                    "activities": 0,
                    "audits": 0,
                    "status": "RUNNING",
                }
        finally:
            async with pool.connection() as conn:
                async with conn.transaction():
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
