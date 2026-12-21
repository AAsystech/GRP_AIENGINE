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

from grp_app.db.repositories.tickets import register_text
from grp_app.tools.registry import ControlledTools, ToolContext, ToolDenied


@pytest.mark.skipif(not os.getenv("GRP_STAGE2_TEST_PASSWORD"), reason="local DB test not enabled")
def test_scoped_tools_use_actual_reference_records_and_enforce_permissions():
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

        try:
            await conn.execute("BEGIN")
            cur = await conn.execute(
                "SELECT org_unit_id,org_name FROM grp.org_units WHERE is_active IS TRUE AND parent_org_unit_id IS NULL LIMIT 1"
            )
            root = await cur.fetchone()
            cur = await conn.execute(
                """INSERT INTO grp.users (user_type_id,first_name,org_unit_id,is_active,is_verified)
                   SELECT user_type_id,'Synthetic',%s,true,true FROM grp.user_type
                   WHERE type_code='CITIZEN' RETURNING user_id""",
                (root["org_unit_id"],),
            )
            citizen = (await cur.fetchone())["user_id"]
            ticket = await register_text(
                conn,
                user_id=citizen,
                idempotency_key=uuid4(),
                request_digest=hashlib.sha256(b"synthetic scope").digest(),
                description="Synthetic issue",
                language="en",
                source_channel="WEB",
            )
            cur = await conn.execute(
                "SELECT run_id FROM grp.ai_runs WHERE ticket_id=%s", (ticket.ticket_id,)
            )
            run_id, lease_token = (await cur.fetchone())["run_id"], uuid4()
            owner = "synthetic-worker"
            await conn.execute(
                """UPDATE grp.ai_runs SET status='RUNNING',lease_owner=%s,lease_token=%s,
                   lease_until=now()+interval '2 minutes' WHERE run_id=%s""",
                (owner, lease_token, run_id),
            )
            ctx = ToolContext(run_id, ticket.ticket_id, owner, lease_token)
            registry = ControlledTools(Pool())
            geo = registry.for_agent("geography", ctx)
            assert (await geo.invoke("get_citizen_geography", {}))["result"]["org_unit_id"] == root[
                "org_unit_id"
            ]
            matches = (
                await geo.invoke("search_locations", {"query": root["org_name"], "limit": 5})
            )["result"]
            assert any(item["org_unit_id"] == root["org_unit_id"] for item in matches)
            with pytest.raises(ToolDenied):
                await geo.invoke("search_employees", {})
            with pytest.raises(ToolDenied):
                await geo.invoke("search_locations", {"query": "ab", "limit": 500})
            with pytest.raises(ToolDenied):
                await geo.invoke("get_citizen_geography", {"ticket_id": ticket.ticket_id + 1})
            route = registry.for_agent("routing_assignment", ctx)
            assert {item["function"]["name"] for item in route.definitions()} == route.names()
            assert "search_employees" not in {
                item["function"]["name"] for item in geo.definitions()
            }
            departments = (await route.invoke("list_departments", {}))["result"]
            assert departments
            department = (
                await route.invoke(
                    "get_department_details", {"department_id": departments[0]["department_id"]}
                )
            )["result"]
            assert department == departments[0]
            with pytest.raises(ToolDenied):
                await geo.invoke(
                    "get_department_details", {"department_id": departments[0]["department_id"]}
                )
            designations = (await route.invoke("list_designations", {}))["result"]
            assert designations
            staff = (await route.invoke("search_employees", {"limit": 5}))["result"]
            assert staff and all(
                "email" not in item and "phone" not in item and "display_name" not in item
                for item in staff
            )
            details = (
                await route.invoke("get_employee_details", {"user_id": staff[0]["user_id"]})
            )["result"]
            assert details == staff[0]
            cur = await conn.execute(
                """SELECT u.user_id,u.department_id,u.role_id,child.org_unit_id AS incident
                   FROM grp.users u JOIN grp.user_type t ON t.user_type_id=u.user_type_id
                   JOIN grp.roles r ON r.role_id=u.role_id JOIN grp.departments d ON d.department_id=u.department_id
                   JOIN grp.org_units child ON child.parent_org_unit_id=u.org_unit_id
                   WHERE t.type_code='GOVT_EMP' AND t.is_active AND u.is_active AND u.is_verified
                     AND u.employment_status='ACTIVE' AND u.availability_status='AVAILABLE'
                     AND r.is_active AND d.is_active AND child.is_active ORDER BY u.user_id LIMIT 1"""
            )
            ancestor_employee = await cur.fetchone()
            assert ancestor_employee is not None
            candidates = (
                await route.invoke(
                    "search_employees",
                    {
                        "department_id": ancestor_employee["department_id"],
                        "role_id": ancestor_employee["role_id"],
                        "org_unit_id": ancestor_employee["incident"],
                        "limit": 50,
                    },
                )
            )["result"]
            assert ancestor_employee["user_id"] in {item["user_id"] for item in candidates}
            jurisdiction = (
                await route.invoke("get_employee_jurisdiction", {"user_id": staff[0]["user_id"]})
            )["result"]
            assert jurisdiction["user_id"] == staff[0]["user_id"]
            for bad in (
                ToolContext(run_id, ticket.ticket_id + 1, owner, lease_token),
                ToolContext(run_id, ticket.ticket_id, owner, uuid4()),
            ):
                with pytest.raises(ToolDenied):
                    await registry.for_agent("geography", bad).invoke("get_citizen_geography", {})
            limited = registry.for_agent("geography", ctx, maximum=1)
            with pytest.raises(ToolDenied):
                await limited.invoke("not_authorized", {})
            with pytest.raises(ToolDenied):
                await limited.invoke("get_citizen_geography", {})
        finally:
            await conn.rollback()
            await conn.close()

    if sys.platform == "win32":
        asyncio.run(
            exercise(), loop_factory=lambda: asyncio.SelectorEventLoop(selectors.SelectSelector())
        )
    else:
        asyncio.run(exercise())
