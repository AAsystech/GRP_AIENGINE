"""Injected model outputs exercise real graph, history and checkpoint behavior."""

import asyncio
import hashlib
import os
import selectors
import sys
from uuid import uuid4

import pytest
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from grp_app.agents.registry import (
    GeographyResult,
    IntakeResult,
    RoutingResult,
    SupervisorDecision,
)
from grp_app.db.repositories.tickets import register_text
from grp_app.providers.openrouter import (
    CertifiedFinding,
    ProviderResult,
    SYNTHETIC_TEXT,
    SyntheticFixturePolicy,
)
from grp_app.tools.registry import ToolContext
from grp_app.runtime.checkpoints import CheckpointFactory
from grp_app.agents.supervisor.orchestration import SupervisorExecutor


class StoppedBeforeBusinessWrite(Exception):
    pass


@pytest.mark.skipif(not os.getenv("GRP_STAGE2_TEST_PASSWORD"), reason="local DB test not enabled")
@pytest.mark.parametrize(
    "bad_first_route,missing_first_route,declined_assumption",
    [(False, False, False), (True, False, False), (False, True, False), (False, False, True)],
)
def test_supervisor_graph_delegates_dynamically_and_reaches_persistence_boundary(
    bad_first_route, missing_first_route, declined_assumption
):
    async def exercise():
        pool = AsyncConnectionPool(
            conninfo="host=127.0.0.1 port=55435 dbname=grp_dev user=grp_app",
            kwargs={"password": os.environ["GRP_STAGE2_TEST_PASSWORD"], "row_factory": dict_row},
            min_size=1,
            max_size=5,
            open=False,
        )
        await pool.open()
        run_id = user_id = ticket_id = None
        token = uuid4()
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
                           SELECT user_type_id,'Synthetic graph',true FROM grp.user_type
                           WHERE type_code='CITIZEN' RETURNING user_id"""
                    )
                    user_id = (await cur.fetchone())["user_id"]
                    ticket = await register_text(
                        conn,
                        user_id=user_id,
                        idempotency_key=uuid4(),
                        request_digest=hashlib.sha256(b"synthetic graph").digest(),
                        description=SYNTHETIC_TEXT["water_en"],
                        language="en",
                        source_channel="WEB",
                    )
                    ticket_id = ticket.ticket_id
                    cur = await conn.execute(
                        "SELECT run_id FROM grp.ai_runs WHERE ticket_id=%s", (ticket_id,)
                    )
                    run_id = (await cur.fetchone())["run_id"]
                    policy = SyntheticFixturePolicy(bytes([4]) * 32)
                    signature = policy.issue_marker(run_id, ticket_id, user_id, "water_en")
                    await conn.execute(
                        """UPDATE grp.ai_runs SET status='RUNNING',lease_owner='test',lease_token=%s,
                           lease_until=clock_timestamp()+interval '2 minutes',input_data=%s WHERE run_id=%s""",
                        (
                            token,
                            Jsonb(
                                {
                                    "synthetic_fixture": {
                                        "fixture_id": "water_en",
                                        "signature": signature,
                                    }
                                }
                            ),
                            run_id,
                        ),
                    )
            scope = ToolContext(run_id, ticket_id, "test", token)
            actions = []
            routing_calls = 0

            class InjectedRegistry:
                async def invoke(self, agent, context, scope, prior, budget):
                    nonlocal routing_calls
                    await budget.consume()
                    previous = {finding.agent for finding in prior}
                    if agent == "supervisor":
                        if (
                            missing_first_route
                            and routing_calls == 0
                            and {"geography", "grievance_intake"}.issubset(previous)
                            and not any(
                                "Missing specialist findings" in finding.content
                                for finding in prior
                            )
                        ):
                            action = "unresolved"
                        elif (
                            bad_first_route
                            and routing_calls == 1
                            and any("system_feedback" in finding.content for finding in prior)
                        ):
                            action = "routing_assignment"
                        else:
                            action = next(
                                (
                                    name
                                    for name in (
                                        "geography",
                                        "grievance_intake",
                                        "routing_assignment",
                                    )
                                    if name not in previous
                                ),
                                "finalize",
                            )
                        actions.append(action)
                        output = SupervisorDecision(
                            next_action=action, reason="Synthetic test delegation"
                        )
                    elif agent == "geography":
                        output = GeographyResult(
                            location_id=employee["org_unit_id"],
                            source="registered_assumption",
                            evidence="Synthetic test evidence",
                            uncertainty=[],
                        )
                    elif agent == "grievance_intake":
                        output = IntakeResult(
                            title="Synthetic title",
                            summary="Synthetic summary",
                            category="Synthetic",
                            subcategory=None,
                            language="en",
                            location_clues=[],
                            explicit_location=False,
                            uncertainty=[],
                        )
                    else:
                        routing_calls += 1
                        output = RoutingResult(
                            department_id=employee["department_id"],
                            employee_id=None if declined_assumption else employee["user_id"],
                            unresolved_reason="LOCATION_UNRESOLVED"
                            if declined_assumption
                            else None,
                            rationale="Synthetic directory test",
                        )
                    content = output.model_dump_json()
                    evidence = {}
                    if agent == "geography":
                        evidence = {"locations": [employee["org_unit_id"]]}
                    elif agent == "routing_assignment":
                        evidence = (
                            {}
                            if bad_first_route and routing_calls == 1
                            else {
                                "departments": [employee["department_id"]],
                                "employees": [employee["user_id"]],
                            }
                        )
                    finding = CertifiedFinding(
                        agent,
                        content,
                        policy._finding_signature(context, agent, content, evidence),
                        evidence,
                    )
                    return finding, ProviderResult(
                        output, (), "injected-model", None, None, None, None
                    )

            class StopRouting:
                async def persist(self, scope, outcome, execution_id, *, intake, geography, guard):
                    if declined_assumption:
                        assert outcome.employee_id is None and outcome.location_id is None
                        assert outcome.unresolved_reason == "LOCATION_UNRESOLVED"
                    else:
                        assert outcome.employee_id == employee["user_id"]
                    assert (
                        intake.title == "Synthetic title"
                        and geography.location_id == employee["org_unit_id"]
                    )
                    raise StoppedBeforeBusinessWrite

            executor = SupervisorExecutor(pool, policy, InjectedRegistry(), StopRouting())
            async with CheckpointFactory(pool).open(scope) as saver:
                with pytest.raises(StoppedBeforeBusinessWrite):
                    await executor(scope, saver)
                # A completed graph reuses the persisted decision on retry without extra model calls.
                with pytest.raises(StoppedBeforeBusinessWrite):
                    await executor(scope, saver)
            expected = ["geography", "grievance_intake", "routing_assignment", "finalize"]
            if missing_first_route:
                expected.insert(2, "unresolved")
            if bad_first_route:
                expected += ["routing_assignment", "finalize"]
            assert actions == expected
            async with pool.connection() as conn:
                cur = await conn.execute(
                    "SELECT count(*) AS count FROM grp.ai_agent_executions WHERE run_id=%s AND parent_execution_id IS NOT NULL",
                    (run_id,),
                )
                assert (await cur.fetchone())["count"] == (
                    10 if bad_first_route else 8 if missing_first_route else 7
                )
                cur = await conn.execute(
                    "SELECT status FROM grp.ai_runs WHERE run_id=%s", (run_id,)
                )
                assert (await cur.fetchone())["status"] == "RUNNING"
                cur = await conn.execute(
                    "SELECT count(DISTINCT checkpoint_ns) AS count FROM langgraph.checkpoints WHERE thread_id=%s",
                    (str(run_id),),
                )
                assert (await cur.fetchone())["count"] >= 4
        finally:
            if run_id is not None:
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
                        await conn.execute(
                            "DELETE FROM grp.ticket_activity WHERE ticket_id=%s", (ticket_id,)
                        )
                        await conn.execute(
                            "DELETE FROM grp.tickets WHERE ticket_id=%s", (ticket_id,)
                        )
                        await conn.execute("DELETE FROM grp.users WHERE user_id=%s", (user_id,))
            await pool.close()

    if sys.platform == "win32":
        asyncio.run(
            exercise(), loop_factory=lambda: asyncio.SelectorEventLoop(selectors.SelectSelector())
        )
    else:
        asyncio.run(exercise())
