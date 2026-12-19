"""Agent-owned investigation graph with bounded model/tool loops."""

from langgraph.graph import END, START, StateGraph

from grp_app.agents.graph_support import InvestigationDriver, record_fields
from .state import State


def observe(name, value, observed):
    if name in {"list_departments", "get_department_details"}:
        record_fields(value, observed, {"department_id": "departments"})
    if name in {"search_employees", "get_employee_details", "get_employee_jurisdiction"}:
        record_fields(value, observed, {"user_id": "employees"})


def route(state: State):
    if state.get("output") is not None:
        return "validate"
    return "tools" if state.get("pending") else "reason"


async def run_graph(agent, context, scope, prior, budget):
    driver = InvestigationDriver(agent, context, scope, prior, budget, observe)
    builder = StateGraph(State)
    builder.add_node("prepare", driver.prepare)
    builder.add_node("reason", driver.reason)
    builder.add_node("tools", driver.execute_tools)
    builder.add_node("validate", driver.validate)
    builder.add_edge(START, "prepare")
    builder.add_edge("prepare", "reason")
    builder.add_conditional_edges(
        "reason", route, {"reason": "reason", "tools": "tools", "validate": "validate"}
    )
    builder.add_edge("tools", "reason")
    builder.add_edge("validate", END)
    state = await builder.compile().ainvoke({})
    return driver.unpack(state)
