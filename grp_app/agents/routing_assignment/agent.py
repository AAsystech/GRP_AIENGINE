from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from grp_app.agents.base import Agent
from grp_app.agents.routing_assignment.schemas import RoutingResult


class RoutingAssignmentAgent(Agent):
    name = "routing_assignment"
    description = "Investigate an appropriate department and eligible official."
    capabilities = ("department_identification", "employee_discovery", "jurisdiction_analysis")
    output_type = RoutingResult

    async def invoke(self, context, scope, prior, budget):
        """Run this specialist's bounded investigation in its own subgraph."""

        class State(TypedDict, total=False):
            prepared: bool
            completed: bool

        result = []

        def prepare(state: State):
            tools = self.tools.for_agent(self.name, scope, self.max_tool_calls)
            if "search_employees" not in tools.names():
                raise ValueError("Required specialist tool is unavailable")
            return {"prepared": True}

        async def investigate(state: State):
            if not state.get("prepared"):
                raise ValueError("Specialist investigation was not prepared")
            result.append(
                await super(RoutingAssignmentAgent, self).invoke(context, scope, prior, budget)
            )
            return {"completed": True}

        graph = StateGraph(State)
        graph.add_node("prepare", prepare)
        graph.add_node("investigate", investigate)
        graph.add_edge(START, "prepare")
        graph.add_edge("prepare", "investigate")
        graph.add_edge("investigate", END)
        final = await graph.compile(checkpointer=False).ainvoke({}, durability="async")
        if not final.get("completed") or len(result) != 1:
            raise ValueError("Specialist investigation did not complete")
        return result[0]
