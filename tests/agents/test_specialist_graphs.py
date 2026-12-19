import asyncio
from types import SimpleNamespace
from uuid import uuid4

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from typing import TypedDict

from grp_app.agents.geography.agent import GeographyAgent
from grp_app.agents.geography.schemas import GeographyResult
from grp_app.agents.routing_assignment.agent import RoutingAssignmentAgent
from grp_app.agents.routing_assignment.schemas import RoutingResult
from grp_app.providers.openrouter import PrivacyDenied, ProviderResult, ToolCall
from grp_app.tools.registry import ToolContext


@pytest.mark.parametrize("agent_type", [GeographyAgent, RoutingAssignmentAgent])
@pytest.mark.parametrize("interrupt", [False, True])
def test_specialist_graph_executes_conditional_tool_loop_with_checkpoint(
    agent_type, interrupt, monkeypatch
):
    async def exercise():
        async def current(*args):
            return True

        monkeypatch.setattr("grp_app.agents.graph_support.grievance_context_is_current", current)

        class Connection:
            async def __aenter__(self):
                return object()

            async def __aexit__(self, *args):
                return False

        class Pool:
            def connection(self):
                return Connection()

        class Policy:
            def _check(self, context):
                pass

            def _finding_signature(self, context, agent, content, evidence):
                return "signature"

            def verify_finding(self, context, finding):
                assert finding.signature == "signature"

        attempts = []
        model_calls = []

        class Tools:
            def __init__(self):
                self.pool = Pool()
                self.calls = 0

            def names(self):
                return agent_type.permitted_tools

            def definitions(self):
                return [{"type": "function"}]

            async def invoke(self, name, arguments):
                self.calls += 1
                attempts.append(name)
                if interrupt and len(attempts) == 1:
                    raise RuntimeError("simulated interruption")
                return {"org_unit_id": 123} if name == "search_locations" else {"department_id": 7}

        class Controlled:
            def for_agent(self, *args):
                return Tools()

        class Provider:
            policy = Policy()

            async def _reason(self, messages, budget, **kwargs):
                model_calls.append(1)
                if not any(m.get("role") == "tool" for m in messages):
                    name = (
                        "search_locations" if agent_type is GeographyAgent else "list_departments"
                    )
                    return ProviderResult(
                        None, (ToolCall("call-1", name, {}),), "model", "provider", 1, 2, 0.1
                    )
                out = (
                    GeographyResult(
                        location_id=123, source="explicit", evidence="reference", uncertainty=[]
                    )
                    if agent_type is GeographyAgent
                    else RoutingResult(
                        department_id=7,
                        employee_id=None,
                        unresolved_reason="NO_ELIGIBLE_EMPLOYEE",
                        rationale="No eligible staff",
                    )
                )
                return ProviderResult(out, (), "model", "provider", 1, 2, 0.1)

        context = SimpleNamespace(
            transcript=None, transcript_signature=None, source_text="fictional report"
        )
        scope = ToolContext(uuid4(), 1, "test", uuid4())
        agent = agent_type(Provider(), Controlled())

        class ParentState(TypedDict, total=False):
            result: dict

        async def invoke(state):
            finding, result = await agent.invoke(context, scope, [], object())
            return {
                "result": {
                    "content": finding.content,
                    "evidence": finding.evidence,
                    "calls": result.input_tokens,
                }
            }

        builder = StateGraph(ParentState)
        builder.add_node("specialist", invoke)
        builder.add_edge(START, "specialist")
        builder.add_edge("specialist", END)
        saver = InMemorySaver()
        config = {"configurable": {"thread_id": str(scope.run_id)}}
        graph = builder.compile(checkpointer=saver)
        if interrupt:
            with pytest.raises(RuntimeError, match="simulated interruption"):
                await graph.ainvoke({}, config)
            context.source_text = "changed fictional input"
            with pytest.raises(PrivacyDenied, match="Checkpoint context"):
                await graph.ainvoke(None, config)
            context.source_text = "fictional report"
            result = await graph.ainvoke(None, config)
        else:
            result = await graph.ainvoke({}, config)
        assert len(model_calls) == 2
        assert result["result"]["calls"] == 2
        key = "locations" if agent_type is GeographyAgent else "departments"
        assert result["result"]["evidence"][key] == ([123] if key == "locations" else [7])
        checkpoints = [entry async for entry in saver.alist(config)]
        assert checkpoints
        all_namespaces = {key[1] for key in saver.storage}
        assert any(name for name in all_namespaces)

    asyncio.run(exercise())
