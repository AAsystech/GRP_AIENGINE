import asyncio
import hashlib
import os
import selectors
import sys
from contextlib import asynccontextmanager
from uuid import uuid4, uuid5

import psycopg
import pytest
from psycopg.rows import dict_row

from grp_app.agents.registry import GeographyResult, IntakeResult
from grp_app.db.repositories.assignments import assigned_case
from grp_app.db.repositories.geography import ancestors
from grp_app.db.repositories.routing import RoutingConflict, RoutingOutcome, RoutingPersistence
from grp_app.db.repositories.tickets import list_owned_tickets, register_text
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
def test_assignment_persistence_is_fenced_validated_and_idempotent():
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
                """SELECT u.user_id,u.department_id,u.org_unit_id,u.role_id FROM grp.users u
                   JOIN grp.user_type t ON t.user_type_id=u.user_type_id
                   JOIN grp.roles r ON r.role_id=u.role_id JOIN grp.departments d ON d.department_id=u.department_id
                   JOIN grp.org_units g ON g.org_unit_id=u.org_unit_id
                   WHERE t.type_code='GOVT_EMP' AND t.is_active AND u.is_active AND u.is_verified
                     AND u.employment_status='ACTIVE' AND u.availability_status='AVAILABLE'
                     AND r.is_active AND d.is_active AND g.is_active
                     AND g.parent_org_unit_id IS NOT NULL LIMIT 1"""
            )
            employee = await cur.fetchone()
            assert employee is not None
            cur = await conn.execute(
                """INSERT INTO grp.users (user_type_id,first_name,is_active)
                   SELECT user_type_id,'Synthetic routing',true FROM grp.user_type
                   WHERE type_code='CITIZEN' RETURNING user_id"""
            )
            citizen = (await cur.fetchone())["user_id"]
            ticket = await register_text(
                conn,
                user_id=citizen,
                idempotency_key=uuid4(),
                request_digest=hashlib.sha256(b"synthetic routing").digest(),
                description="Synthetic routing test",
                language="en",
                source_channel="WEB",
            )
            cur = await conn.execute(
                "SELECT run_id FROM grp.ai_runs WHERE ticket_id=%s", (ticket.ticket_id,)
            )
            run_id, token, execution_id = (await cur.fetchone())["run_id"], uuid4(), uuid4()
            await conn.execute(
                """UPDATE grp.ai_runs SET status='RUNNING',lease_owner='test',lease_token=%s,
                   lease_until=clock_timestamp()+interval '2 minutes' WHERE run_id=%s""",
                (token, run_id),
            )
            await insert_executions(conn, run_id, execution_id)
            scope = ToolContext(run_id, ticket.ticket_id, "test", token)
            outcome = RoutingOutcome(
                operation_id=uuid4(),
                location_id=employee["org_unit_id"],
                department_id=employee["department_id"],
                employee_id=employee["user_id"],
                rationale="Synthetic recommendation grounded in directory records",
            )
            service = RoutingPersistence(Pool())
            with pytest.raises(RoutingConflict):
                await service.persist(
                    ToolContext(run_id, ticket.ticket_id, "test", uuid4()), outcome, execution_id
                )
            with pytest.raises(RoutingConflict):
                await service.persist(
                    scope, outcome.model_copy(update={"employee_id": citizen}), execution_id
                )
            with pytest.raises(RoutingConflict):
                await service.persist(
                    scope, outcome.model_copy(update={"department_id": 999999999}), execution_id
                )
            hierarchy = await ancestors(conn, employee["org_unit_id"])
            assert len(hierarchy) > 1
            with pytest.raises(RoutingConflict):
                await service.persist(
                    scope,
                    outcome.model_copy(update={"location_id": hierarchy[-1]["org_unit_id"]}),
                    execution_id,
                )
            result = await service.persist(scope, outcome, execution_id)
            assert result["routing_status"] == "ASSIGNED" and result["assignment_id"]
            assert await service.persist(scope, outcome, execution_id) == result
            with pytest.raises(RoutingConflict):
                await service.persist(
                    scope, outcome.model_copy(update={"operation_id": uuid4()}), execution_id
                )
            with pytest.raises(RoutingConflict):
                await service.persist(scope, outcome, uuid4())
            await conn.execute(
                """INSERT INTO grp.ticket_activity (ticket_id,activity_type,description,visibility,created_at)
                   VALUES (%s,'INTERNAL_TEST','Private synthetic note','INTERNAL',clock_timestamp())""",
                (ticket.ticket_id,),
            )
            citizen_view = (await list_owned_tickets(conn, citizen, ticket.ticket_id))[0]
            officer_view = await assigned_case(conn, employee["user_id"], ticket.ticket_id)
            assert citizen_view["routing_state"] == "ASSIGNED" and officer_view is not None
            assert any(item["status"] == "ASSIGNED" for item in citizen_view["status_history"])
            assert "Private synthetic note" not in str(citizen_view)
            cur = await conn.execute(
                """SELECT (SELECT count(*) FROM grp.ticket_assignments WHERE ticket_id=%s) AS assignments,
                          (SELECT count(*) FROM grp.ticket_activity WHERE ticket_id=%s AND activity_type='ASSIGNED') AS activities,
                          (SELECT status FROM grp.ai_runs WHERE run_id=%s) AS status""",
                (ticket.ticket_id, ticket.ticket_id, run_id),
            )
            assert await cur.fetchone() == {
                "assignments": 1,
                "activities": 1,
                "status": "COMPLETED",
            }
            cur = await conn.execute(
                "SELECT count(*) AS count FROM grp_audit.audit_events WHERE entity_type='TICKET' AND entity_id=%s AND action='AI_ROUTING'",
                (str(ticket.ticket_id),),
            )
            assert (await cur.fetchone())["count"] == 1
            pending_ticket = await register_text(
                conn,
                user_id=citizen,
                idempotency_key=uuid4(),
                request_digest=hashlib.sha256(b"synthetic pending").digest(),
                description="Synthetic unresolved test",
                language="en",
                source_channel="WEB",
            )
            cur = await conn.execute(
                "SELECT run_id FROM grp.ai_runs WHERE ticket_id=%s", (pending_ticket.ticket_id,)
            )
            pending_run, pending_token, pending_execution = (
                (await cur.fetchone())["run_id"],
                uuid4(),
                uuid4(),
            )
            await conn.execute(
                """UPDATE grp.ai_runs SET status='RUNNING',lease_owner='test',lease_token=%s,
                   lease_until=clock_timestamp()+interval '2 minutes' WHERE run_id=%s""",
                (pending_token, pending_run),
            )
            await insert_executions(conn, pending_run, pending_execution)
            pending_scope = ToolContext(
                pending_run, pending_ticket.ticket_id, "test", pending_token
            )
            pending = RoutingOutcome(
                operation_id=uuid4(),
                location_id=employee["org_unit_id"],
                department_id=employee["department_id"],
                unresolved_reason="NO_ELIGIBLE_EMPLOYEE",
                rationale="Synthetic unresolved result",
            )
            pending_result = await service.persist(pending_scope, pending, pending_execution)
            assert (
                pending_result["routing_status"] == "PENDING"
                and pending_result["assignment_id"] is None
            )
            cur = await conn.execute(
                "SELECT department_id,routing_reason FROM grp.tickets WHERE ticket_id=%s",
                (pending_ticket.ticket_id,),
            )
            assert await cur.fetchone() == {
                "department_id": employee["department_id"],
                "routing_reason": "NO_ELIGIBLE_EMPLOYEE",
            }
            pending_view = (await list_owned_tickets(conn, citizen, pending_ticket.ticket_id))[0]
            assert pending_view["routing_reason"] == "NO_ELIGIBLE_EMPLOYEE"
            assert any(
                item["status"] == "ROUTING_PENDING" for item in pending_view["status_history"]
            )
            await conn.execute(
                "UPDATE grp.tickets SET routing_reason='Private internal detail' WHERE ticket_id=%s",
                (pending_ticket.ticket_id,),
            )
            assert (await list_owned_tickets(conn, citizen, pending_ticket.ticket_id))[0][
                "routing_reason"
            ] is None
            assumed_ticket = await register_text(
                conn,
                user_id=citizen,
                idempotency_key=uuid4(),
                request_digest=hashlib.sha256(b"declined assumption").digest(),
                description="Synthetic report without incident location",
                language="en",
                source_channel="WEB",
            )
            cur = await conn.execute(
                "SELECT run_id FROM grp.ai_runs WHERE ticket_id=%s", (assumed_ticket.ticket_id,)
            )
            assumed_run, assumed_token, assumed_execution = (
                (await cur.fetchone())["run_id"],
                uuid4(),
                uuid4(),
            )
            await conn.execute(
                """UPDATE grp.ai_runs SET status='RUNNING',lease_owner='test',lease_token=%s,
                   lease_until=clock_timestamp()+interval '2 minutes' WHERE run_id=%s""",
                (assumed_token, assumed_run),
            )
            await insert_executions(conn, assumed_run, assumed_execution)
            assumed_scope = ToolContext(
                assumed_run, assumed_ticket.ticket_id, "test", assumed_token
            )
            assumed_geo = GeographyResult(
                location_id=employee["org_unit_id"],
                source="registered_assumption",
                evidence="Registered location is only an assumption",
                uncertainty=["Incident location unknown"],
            )
            assumed_intake = IntakeResult(
                title="Synthetic",
                summary="Incident location unspecified",
                category="Synthetic",
                subcategory=None,
                language="en",
                location_clues=[],
                explicit_location=False,
                uncertainty=[],
            )
            unresolved = RoutingOutcome(
                operation_id=uuid4(),
                location_id=None,
                department_id=employee["department_id"],
                unresolved_reason="LOCATION_UNRESOLVED",
                rationale="Assumption declined",
            )
            with pytest.raises(RoutingConflict):
                await service.persist(
                    assumed_scope, unresolved, assumed_execution, geography=assumed_geo
                )
            pending_assumption = await service.persist(
                assumed_scope,
                unresolved,
                assumed_execution,
                intake=assumed_intake,
                geography=assumed_geo,
            )
            assert pending_assumption["routing_status"] == "PENDING"
            assert pending_assumption["assignment_id"] is None
            cur = await conn.execute(
                "SELECT org_unit_id,routing_reason FROM grp.tickets WHERE ticket_id=%s",
                (assumed_ticket.ticket_id,),
            )
            assert await cur.fetchone() == {
                "org_unit_id": None,
                "routing_reason": "LOCATION_UNRESOLVED",
            }
            protected_ticket = await register_text(
                conn,
                user_id=citizen,
                idempotency_key=uuid4(),
                request_digest=hashlib.sha256(b"synthetic protected").digest(),
                description="Synthetic existing assignment",
                language="en",
                source_channel="WEB",
            )
            cur = await conn.execute(
                "SELECT run_id FROM grp.ai_runs WHERE ticket_id=%s", (protected_ticket.ticket_id,)
            )
            protected_run, protected_token, protected_execution = (
                (await cur.fetchone())["run_id"],
                uuid4(),
                uuid4(),
            )
            await conn.execute(
                """UPDATE grp.ai_runs SET status='RUNNING',lease_owner='test',lease_token=%s,
                   lease_until=clock_timestamp()+interval '2 minutes' WHERE run_id=%s""",
                (protected_token, protected_run),
            )
            await insert_executions(conn, protected_run, protected_execution)
            await conn.execute(
                """INSERT INTO grp.ticket_assignments
                   (ticket_id,assigned_to_user_id,department_id,role_id,org_unit_id,assignment_type,assigned_at)
                   VALUES (%s,%s,%s,%s,%s,'MANUAL',clock_timestamp())""",
                (
                    protected_ticket.ticket_id,
                    employee["user_id"],
                    employee["department_id"],
                    employee["role_id"],
                    employee["org_unit_id"],
                ),
            )
            with pytest.raises(RoutingConflict):
                await service.persist(
                    ToolContext(protected_run, protected_ticket.ticket_id, "test", protected_token),
                    outcome,
                    protected_execution,
                )
            cur = await conn.execute(
                "SELECT count(*) AS count FROM grp.ticket_assignments WHERE ticket_id=%s",
                (protected_ticket.ticket_id,),
            )
            assert (await cur.fetchone())["count"] == 1
        finally:
            await conn.rollback()
            await conn.close()

    if sys.platform == "win32":
        asyncio.run(
            exercise(), loop_factory=lambda: asyncio.SelectorEventLoop(selectors.SelectSelector())
        )
    else:
        asyncio.run(exercise())
