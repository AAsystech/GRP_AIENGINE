from grp_app.agents.investigation import AgentInvestigator
import asyncio
import hashlib
import json
import os
import selectors
import sys
from contextlib import asynccontextmanager
from dataclasses import replace
from uuid import uuid4

import httpx
import psycopg
import pytest
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict

from grp_app.db.repositories.tickets import register_text
from grp_app.db.repositories.executions import DurableBudget, ExecutionHistory
from grp_app.providers.openrouter import (
    SYNTHETIC_TEXT,
    AsyncOpenRouter,
    PrivacyDenied,
    SyntheticContext,
    SyntheticFixturePolicy,
)
from grp_app.tools.registry import ControlledTools, ToolContext


class Output(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str


class Budget:
    async def consume(self):
        pass


@pytest.mark.skipif(not os.getenv("GRP_STAGE2_TEST_PASSWORD"), reason="local DB test not enabled")
def test_agent_tool_conversation_revalidates_fixture_and_certifies_findings():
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

        requests = []

        def handler(request):
            requests.append(json.loads(request.content))
            if len(requests) == 1:
                return httpx.Response(
                    200,
                    json={
                        "choices": [
                            {
                                "message": {
                                    "tool_calls": [
                                        {
                                            "id": "call_1",
                                            "type": "function",
                                            "function": {
                                                "name": "list_departments",
                                                "arguments": "{}",
                                            },
                                        }
                                    ]
                                }
                            }
                        ]
                    },
                )
            return httpx.Response(
                200, json={"choices": [{"message": {"content": '{"title":"Synthetic"}'}}]}
            )

        try:
            cur = await conn.execute(
                """INSERT INTO grp.users (user_type_id,first_name,is_active)
                   SELECT user_type_id,'Synthetic model',true FROM grp.user_type
                   WHERE type_code='CITIZEN' RETURNING user_id"""
            )
            citizen = (await cur.fetchone())["user_id"]
            ticket = await register_text(
                conn,
                user_id=citizen,
                idempotency_key=uuid4(),
                request_digest=hashlib.sha256(b"provider fixture").digest(),
                description=SYNTHETIC_TEXT["water_en"],
                language="en",
                source_channel="WEB",
            )
            cur = await conn.execute(
                "SELECT run_id FROM grp.ai_runs WHERE ticket_id=%s", (ticket.ticket_id,)
            )
            run_id, token = (await cur.fetchone())["run_id"], uuid4()
            policy = SyntheticFixturePolicy(bytes([5]) * 32)
            signature = policy.issue_marker(run_id, ticket.ticket_id, citizen, "water_en")
            await conn.execute(
                """UPDATE grp.ai_runs SET status='RUNNING',lease_owner='test',lease_token=%s,
                   lease_until=clock_timestamp()+interval '2 minutes',input_data=%s WHERE run_id=%s""",
                (
                    token,
                    Jsonb(
                        {"synthetic_fixture": {"fixture_id": "water_en", "signature": signature}}
                    ),
                    run_id,
                ),
            )
            scope = ToolContext(run_id, ticket.ticket_id, "test", token)
            context = SyntheticContext(
                run_id, ticket.ticket_id, citizen, "water_en", signature, SYNTHETIC_TEXT["water_en"]
            )
            tools = ControlledTools(Pool()).for_agent("routing_assignment", scope)
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                provider = AsyncOpenRouter(client, "test-key", "model", "stt", policy)
                finding, result = await AgentInvestigator(provider).investigate(
                    context, "routing_assignment", tools, [], Budget(), Output
                )
                assert result.output.title == "Synthetic" and len(requests) == 2
                assert requests[1]["messages"][-1]["tool_call_id"] == "call_1"
                policy.verify_finding(context, finding)
                assert finding.evidence["departments"]
                with pytest.raises(PrivacyDenied):
                    policy.verify_finding(
                        context, replace(finding, evidence={"departments": [123456789]})
                    )
                history = ExecutionHistory(Pool(), scope)
                assert await history.start(history.parent_id, "supervisor") is None
                execution_id = uuid4()
                assert (
                    await history.start(
                        execution_id, "routing_assignment", parent_id=history.parent_id
                    )
                    is None
                )
                await history.finish(execution_id, finding, result)
                assert (
                    await history.start(
                        execution_id, "routing_assignment", parent_id=history.parent_id
                    )
                    == finding
                )
                durable_budget = DurableBudget(Pool(), scope)
                await durable_budget.consume()
                await durable_budget.consume()
                cur = await conn.execute(
                    "SELECT input_data->>'model_calls' AS calls FROM grp.ai_runs WHERE run_id=%s",
                    (run_id,),
                )
                assert (await cur.fetchone())["calls"] == "2"
                with pytest.raises(PrivacyDenied):
                    await AgentInvestigator(provider).investigate(
                        context,
                        "routing_assignment",
                        tools,
                        [replace(finding, content='{"title":"changed"}')],
                        Budget(),
                        Output,
                    )
                loop_requests = []

                def bounded_handler(request):
                    loop_requests.append(json.loads(request.content))
                    if len(loop_requests) < 10:
                        return httpx.Response(
                            200,
                            json={
                                "choices": [
                                    {
                                        "message": {
                                            "tool_calls": [
                                                {
                                                    "id": f"call_{len(loop_requests)}",
                                                    "type": "function",
                                                    "function": {
                                                        "name": "list_departments",
                                                        "arguments": "{}",
                                                    },
                                                }
                                            ]
                                        }
                                    }
                                ]
                            },
                        )
                    return httpx.Response(
                        200, json={"choices": [{"message": {"content": '{"title":"Bounded"}'}}]}
                    )

                async with httpx.AsyncClient(
                    transport=httpx.MockTransport(bounded_handler)
                ) as bounded_client:
                    bounded = AsyncOpenRouter(bounded_client, "test-key", "model", "stt", policy)
                    bounded_finding, _ = await AgentInvestigator(bounded).investigate(
                        context,
                        "routing_assignment",
                        ControlledTools(Pool()).for_agent("routing_assignment", scope),
                        [],
                        Budget(),
                        Output,
                    )
                    assert json.loads(bounded_finding.content)["title"] == "Bounded"
                    assert len(loop_requests) == 10 and "tools" not in loop_requests[-1]
                correction_requests = []

                def correction_handler(request):
                    correction_requests.append(json.loads(request.content))
                    content = (
                        "private malformed output"
                        if len(correction_requests) == 1
                        else '{"title":"Corrected"}'
                    )
                    return httpx.Response(
                        200, json={"choices": [{"message": {"content": content}}]}
                    )

                async with httpx.AsyncClient(
                    transport=httpx.MockTransport(correction_handler)
                ) as correction_client:
                    corrected = AsyncOpenRouter(
                        correction_client, "test-key", "model", "stt", policy
                    )
                    corrected_finding, _ = await AgentInvestigator(corrected).investigate(
                        context,
                        "routing_assignment",
                        ControlledTools(Pool()).for_agent("routing_assignment", scope),
                        [],
                        Budget(),
                        Output,
                    )
                    assert json.loads(corrected_finding.content)["title"] == "Corrected"
                    assert len(correction_requests) == 2 and "private malformed output" not in str(
                        correction_requests[1]
                    )
                await conn.execute(
                    "UPDATE grp.tickets SET raw_text='private content' WHERE ticket_id=%s",
                    (ticket.ticket_id,),
                )
                with pytest.raises(PrivacyDenied):
                    await AgentInvestigator(provider).investigate(
                        context, "routing_assignment", tools, [], Budget(), Output
                    )
                assert len(requests) == 2
        finally:
            await conn.rollback()
            await conn.close()

    if sys.platform == "win32":
        asyncio.run(
            exercise(), loop_factory=lambda: asyncio.SelectorEventLoop(selectors.SelectSelector())
        )
    else:
        asyncio.run(exercise())
