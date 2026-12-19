import asyncio
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from pydantic import ValidationError

from grp_app.agents.registry import Stage2Registry, SupervisorDecision
from grp_app.tools.registry import ControlledTools, ToolContext


def test_registry_contains_only_approved_independent_agents():
    registry = Stage2Registry(AsyncMock(), ControlledTools(None))
    assert set(registry._agents) == {
        "supervisor",
        "grievance_intake",
        "geography",
        "routing_assignment",
    }
    assert registry.get("geography").capabilities
    assert registry.get("routing_assignment").output_type.__name__ == "RoutingResult"
    with pytest.raises(ValueError, match="Unregistered"):
        registry.get("resolution_planning")
    with pytest.raises(ValidationError):
        SupervisorDecision(next_action="resolution_planning", reason="invalid")


@pytest.mark.parametrize(
    "agent,schema,required,forbidden",
    [
        ("supervisor", "SupervisorDecision", set(), {"search_locations", "search_employees"}),
        ("grievance_intake", "IntakeResult", set(), {"search_locations", "search_employees"}),
        ("geography", "GeographyResult", {"search_locations"}, {"search_employees"}),
        (
            "routing_assignment",
            "RoutingResult",
            {"search_locations", "search_employees"},
            {"get_citizen_geography"},
        ),
    ],
)
def test_agent_invocation_uses_its_own_scoped_tools_and_schema(agent, schema, required, forbidden):
    async def exercise():
        provider = AsyncMock()
        registry = Stage2Registry(provider, ControlledTools(None))
        scope = ToolContext(uuid4(), 1, "synthetic", uuid4())
        if agent in {"geography", "routing_assignment"}:
            with patch(f"grp_app.agents.{agent}.graph.run_graph", new_callable=AsyncMock) as invoke:
                invoke.return_value = ("finding", "metadata")
                result = await registry.invoke(agent, "context", scope, [], "budget")
            actual_agent, _, actual_scope, _, _ = invoke.await_args.args
            assert actual_agent.name == agent and actual_scope == scope
            assert actual_agent.output_type.__name__ == schema
            names = actual_agent.permitted_tools
        else:
            with patch(
                "grp_app.agents.base.AgentInvestigator.investigate", new_callable=AsyncMock
            ) as invoke:
                invoke.return_value = ("finding", "metadata")
                result = await registry.invoke(agent, "context", scope, [], "budget")
            args = invoke.await_args.args
            assert args[1] == agent and args[2].context == scope
            assert args[-1].__name__ == schema
            names = args[2].names()
        assert result == ("finding", "metadata")
        assert required <= names and not forbidden.intersection(names)

    asyncio.run(exercise())
