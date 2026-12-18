"""Lease-scoped, typed discovery tools for the approved specialists."""

import json
from dataclasses import dataclass, field
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from grp_app.db.repositories import discovery, geography


class ToolDenied(Exception):
    pass


class ToolArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class NoArgs(ToolArgs):
    pass


class SearchLocation(ToolArgs):
    query: str = Field(min_length=2, max_length=160)
    limit: int = Field(default=20, ge=1, le=50)


class LocationId(ToolArgs):
    org_unit_id: int = Field(gt=0)


class ChildrenArgs(LocationId):
    limit: int = Field(default=20, ge=1, le=50)


class DesignationArgs(ToolArgs):
    department_id: int | None = Field(default=None, gt=0)


class DepartmentId(ToolArgs):
    department_id: int = Field(gt=0)


class EmployeeSearch(ToolArgs):
    department_id: int | None = Field(default=None, gt=0)
    role_id: int | None = Field(default=None, gt=0)
    org_unit_id: int | None = Field(default=None, gt=0)
    limit: int = Field(default=20, ge=1, le=50)


class EmployeeId(ToolArgs):
    user_id: int = Field(gt=0)


@dataclass(frozen=True)
class ToolContext:
    run_id: UUID
    ticket_id: int
    lease_owner: str
    lease_token: UUID = field(repr=False)

    def __post_init__(self):
        if (
            not isinstance(self.run_id, UUID)
            or type(self.ticket_id) is not int
            or self.ticket_id <= 0
            or not isinstance(self.lease_token, UUID)
            or not isinstance(self.lease_owner, str)
            or not 1 <= len(self.lease_owner) <= 100
        ):
            raise ValueError("Invalid run scope")


TOOL_SCHEMAS = {
    "search_locations": SearchLocation,
    "get_location_details": LocationId,
    "get_location_ancestors": LocationId,
    "get_location_children": ChildrenArgs,
    "get_citizen_geography": NoArgs,
    "list_departments": NoArgs,
    "get_department_details": DepartmentId,
    "list_designations": DesignationArgs,
    "search_employees": EmployeeSearch,
    "get_employee_details": EmployeeId,
    "get_employee_jurisdiction": EmployeeId,
}

TOOL_DESCRIPTIONS = {
    "search_locations": "Search active authoritative geographical names.",
    "get_location_details": "Get details of an active geographical unit.",
    "get_location_ancestors": "Find the ancestors of a geographical unit.",
    "get_location_children": "Find active children of a geographical unit.",
    "get_citizen_geography": "Get the submitting citizen's registered geographical unit.",
    "list_departments": "List active departments and their descriptions.",
    "get_department_details": "Get an active department's details.",
    "list_designations": "List active government employee designations.",
    "search_employees": "Search available officials; an incident org_unit_id includes officials at ancestor jurisdictions.",
    "get_employee_details": "Get an eligible official's non-contact reference details.",
    "get_employee_jurisdiction": "Get an eligible official's assigned geographical unit.",
}

LOCATION_TOOLS = frozenset(
    {"search_locations", "get_location_details", "get_location_ancestors", "get_location_children"}
)
PERMISSIONS = {
    "geography": LOCATION_TOOLS | {"get_citizen_geography"},
    "routing_assignment": LOCATION_TOOLS
    | {
        "list_departments",
        "get_department_details",
        "list_designations",
        "search_employees",
        "get_employee_details",
        "get_employee_jurisdiction",
    },
    "grievance_intake": frozenset(),
    "supervisor": frozenset(),
}


class AgentTools:
    def __init__(self, pool, agent: str, context: ToolContext, maximum: int = 20):
        if agent not in PERMISSIONS or not 0 <= maximum <= 20:
            raise ToolDenied("Tool access is unavailable")
        self.pool, self.agent, self.context, self.maximum = pool, agent, context, maximum
        self.calls = 0

    def names(self) -> frozenset[str]:
        return PERMISSIONS[self.agent]

    def definitions(self) -> list[dict]:
        """Expose only this agent's bounded, typed tool interface."""
        return [
            {
                "type": "function",
                "function": {
                    "name": name,
                    "description": TOOL_DESCRIPTIONS[name],
                    "parameters": TOOL_SCHEMAS[name].model_json_schema(),
                },
            }
            for name in sorted(self.names())
        ]

    async def invoke(self, name: str, arguments: dict) -> dict:
        self.calls += 1
        if self.calls > self.maximum:
            raise ToolDenied("Tool-call limit exceeded")
        if name not in self.names() or name not in TOOL_SCHEMAS:
            raise ToolDenied("Tool access is not permitted")
        if not isinstance(arguments, dict):
            raise ToolDenied("Invalid tool arguments")
        try:
            args = TOOL_SCHEMAS[name].model_validate(arguments, strict=True)
        except ValidationError:
            raise ToolDenied("Invalid tool arguments") from None
        ctx = self.context
        async with self.pool.connection() as conn:
            if not await discovery.lease_is_live(
                conn, ctx.run_id, ctx.ticket_id, ctx.lease_owner, ctx.lease_token
            ):
                raise ToolDenied("Run ownership is unavailable")
            if name == "search_locations":
                result = await geography.search_locations(conn, args.query, args.limit)
            elif name == "get_location_details":
                result = await geography.location_details(conn, args.org_unit_id)
            elif name == "get_location_ancestors":
                result = await geography.ancestors(conn, args.org_unit_id)
            elif name == "get_location_children":
                result = await geography.location_children(conn, args.org_unit_id, args.limit)
            elif name == "get_citizen_geography":
                result = {"org_unit_id": await discovery.registered_geography(conn, ctx.ticket_id)}
            elif name == "list_departments":
                result = await discovery.departments(conn)
            elif name == "get_department_details":
                result = await discovery.department_details(conn, args.department_id)
            elif name == "list_designations":
                result = await discovery.designations(conn, args.department_id)
            elif name == "search_employees":
                result = await discovery.employees(
                    conn, args.department_id, args.role_id, args.org_unit_id, args.limit
                )
            elif name == "get_employee_details":
                result = await discovery.employee_details(conn, args.user_id)
            else:
                result = await discovery.employee_jurisdiction(conn, args.user_id)
            if not await discovery.lease_is_live(
                conn, ctx.run_id, ctx.ticket_id, ctx.lease_owner, ctx.lease_token
            ):
                raise ToolDenied("Run ownership is unavailable")
        if len(json.dumps(result, ensure_ascii=False, default=str)) > 32_000:
            raise ToolDenied("Tool result exceeds the permitted size")
        return {"result": result}


class ControlledTools:
    def __init__(self, pool):
        self.pool = pool

    def for_agent(self, agent: str, context: ToolContext, maximum: int = 20) -> AgentTools:
        return AgentTools(self.pool, agent, context, maximum)
