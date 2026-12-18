"""Atomic, lease-fenced validation and persistence of a routing outcome."""

import hashlib
import json
from typing import Literal
from uuid import UUID, uuid5

from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, model_validator

from grp_app.tools.registry import ToolContext
from grp_app.agents.registry import GeographyResult, IntakeResult
from grp_app.db.repositories.executions import guarded_connection


class RoutingConflict(Exception):
    """Ownership, a prior decision, or current reference data prevents a write."""


class RoutingOutcome(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    operation_id: UUID
    location_id: int | None = Field(default=None, gt=0)
    department_id: int | None = Field(default=None, gt=0)
    employee_id: int | None = Field(default=None, gt=0)
    unresolved_reason: (
        Literal["LOCATION_UNRESOLVED", "DEPARTMENT_UNRESOLVED", "NO_ELIGIBLE_EMPLOYEE"] | None
    ) = None
    rationale: str = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def validate_combination(self):
        if self.employee_id is not None:
            if (
                self.unresolved_reason is not None
                or self.location_id is None
                or self.department_id is None
            ):
                raise ValueError("Assignment requires a location and department")
        elif self.unresolved_reason is None:
            raise ValueError("Unassigned outcome requires a reason")
        elif self.unresolved_reason == "LOCATION_UNRESOLVED" and self.location_id is not None:
            raise ValueError("Unresolved location cannot have a selected location")
        elif self.unresolved_reason == "DEPARTMENT_UNRESOLVED" and (
            self.location_id is None or self.department_id is not None
        ):
            raise ValueError("Unresolved department requires a location and no department")
        elif self.unresolved_reason == "NO_ELIGIBLE_EMPLOYEE" and (
            self.location_id is None or self.department_id is None
        ):
            raise ValueError("Pending employee requires a location and department")
        return self


class RoutingPersistence:
    def __init__(self, pool):
        self.pool = pool

    async def persist(
        self,
        scope: ToolContext,
        outcome: RoutingOutcome,
        execution_id: UUID,
        *,
        intake: IntakeResult | None = None,
        geography: GeographyResult | None = None,
        guard=None,
    ) -> dict:
        outcome = RoutingOutcome.model_validate(outcome.model_dump(), strict=True)
        if intake is not None:
            intake = IntakeResult.model_validate(intake.model_dump(), strict=True)
        if geography is not None:
            geography = GeographyResult.model_validate(geography.model_dump(), strict=True)
            declined_assumption = (
                geography.source == "registered_assumption"
                and geography.location_id is not None
                and outcome.location_id is None
                and outcome.unresolved_reason == "LOCATION_UNRESOLVED"
                and intake is not None
                and not intake.explicit_location
            )
            if geography.location_id != outcome.location_id and not declined_assumption:
                raise RoutingConflict("Geographic result is inconsistent")
        if not isinstance(execution_id, UUID):
            raise RoutingConflict("Execution record is unavailable")
        digest = hashlib.sha256(
            outcome.model_dump_json().encode("utf-8")
            + b"\0"
            + execution_id.bytes
            + b"\0"
            + json.dumps(
                {
                    "intake": intake.model_dump(mode="json") if intake else None,
                    "geography": geography.model_dump(mode="json") if geography else None,
                },
                sort_keys=True,
                ensure_ascii=False,
            ).encode("utf-8")
        ).hexdigest()
        async with guarded_connection(self.pool, guard) as conn:
            async with conn.transaction():
                cur = await conn.execute(
                    """SELECT status,output_data FROM grp.ai_runs WHERE run_id=%s AND ticket_id=%s
                       FOR UPDATE""",
                    (scope.run_id, scope.ticket_id),
                )
                run = await cur.fetchone()
                if run and run["status"] == "COMPLETED":
                    previous = run["output_data"] or {}
                    if (
                        previous.get("operation_id") == str(outcome.operation_id)
                        and previous.get("digest") == digest
                    ):
                        return previous
                    raise RoutingConflict("A different outcome is already recorded")
                cur = await conn.execute(
                    """SELECT 1 FROM grp.ai_runs WHERE run_id=%s AND ticket_id=%s AND status='RUNNING'
                       AND lease_owner=%s AND lease_token=%s AND lease_until>clock_timestamp()""",
                    (scope.run_id, scope.ticket_id, scope.lease_owner, scope.lease_token),
                )
                if not await cur.fetchone():
                    raise RoutingConflict("Run ownership is unavailable")
                cur = await conn.execute(
                    "SELECT ticket_id,current_status,routing_status FROM grp.tickets WHERE ticket_id=%s FOR UPDATE",
                    (scope.ticket_id,),
                )
                ticket = await cur.fetchone()
                if (
                    not ticket
                    or ticket["current_status"] != "OPEN"
                    or ticket["routing_status"] != "PENDING"
                ):
                    raise RoutingConflict("Ticket is unavailable")
                cur = await conn.execute(
                    """SELECT 1 FROM grp.ai_agent_executions WHERE execution_id=%s AND run_id=%s
                       AND parent_execution_id=%s AND agent_name='routing_assignment'
                       AND status='COMPLETED' FOR SHARE""",
                    (execution_id, scope.run_id, uuid5(scope.run_id, "supervisor-root")),
                )
                if not await cur.fetchone():
                    raise RoutingConflict("Execution record is unavailable")
                cur = await conn.execute(
                    "SELECT 1 FROM grp.ticket_assignments WHERE ticket_id=%s",
                    (scope.ticket_id,),
                )
                if await cur.fetchone():
                    raise RoutingConflict("Ticket already has a current assignment")
                if outcome.location_id is not None:
                    cur = await conn.execute(
                        "SELECT 1 FROM grp.org_units WHERE org_unit_id=%s AND is_active IS TRUE FOR SHARE",
                        (outcome.location_id,),
                    )
                    if not await cur.fetchone():
                        raise RoutingConflict("Location is unavailable")
                if outcome.department_id is not None:
                    cur = await conn.execute(
                        "SELECT 1 FROM grp.departments WHERE department_id=%s AND is_active IS TRUE FOR SHARE",
                        (outcome.department_id,),
                    )
                    if not await cur.fetchone():
                        raise RoutingConflict("Department is unavailable")
                assignment_id = None
                if outcome.employee_id is not None:
                    cur = await conn.execute(
                        """SELECT u.user_id,u.role_id,u.department_id,u.org_unit_id FROM grp.users u
                           JOIN grp.user_type t ON t.user_type_id=u.user_type_id
                           JOIN grp.roles r ON r.role_id=u.role_id
                           JOIN grp.departments d ON d.department_id=u.department_id
                           WHERE u.user_id=%s AND u.department_id=%s AND t.type_code='GOVT_EMP'
                             AND t.is_active IS TRUE AND u.is_active IS TRUE AND u.is_verified IS TRUE
                             AND u.employment_status='ACTIVE' AND u.availability_status='AVAILABLE'
                             AND r.is_active IS TRUE AND d.is_active IS TRUE
                           FOR SHARE OF u,t,r,d""",
                        (outcome.employee_id, outcome.department_id),
                    )
                    employee = await cur.fetchone()
                    if not employee or employee["org_unit_id"] is None:
                        raise RoutingConflict("Employee is unavailable")
                    # Lock each visited unit before trusting its parent; a
                    # concurrent hierarchy change cannot invalidate a route.
                    current, visited, contained = outcome.location_id, set(), False
                    for _ in range(21):
                        if current is None or current in visited:
                            break
                        visited.add(current)
                        cur = await conn.execute(
                            """SELECT org_unit_id,parent_org_unit_id FROM grp.org_units
                               WHERE org_unit_id=%s AND is_active IS TRUE FOR SHARE""",
                            (current,),
                        )
                        unit = await cur.fetchone()
                        if not unit:
                            break
                        if unit["org_unit_id"] == employee["org_unit_id"]:
                            contained = True
                            break
                        current = unit["parent_org_unit_id"]
                    if not contained:
                        raise RoutingConflict("Employee jurisdiction is unavailable")
                    cur = await conn.execute(
                        """INSERT INTO grp.ticket_assignments
                           (ticket_id,assigned_to_user_id,department_id,role_id,org_unit_id,
                            ai_execution_id,assignment_type,assignment_reason,assigned_at)
                           VALUES (%s,%s,%s,%s,%s,%s,'AI',%s,clock_timestamp()) RETURNING assignment_id""",
                        (
                            scope.ticket_id,
                            employee["user_id"],
                            employee["department_id"],
                            employee["role_id"],
                            employee["org_unit_id"],
                            execution_id,
                            outcome.rationale,
                        ),
                    )
                    assignment_id = (await cur.fetchone())["assignment_id"]
                routing_status = "ASSIGNED" if assignment_id else "PENDING"
                await conn.execute(
                    """UPDATE grp.tickets SET org_unit_id=%s,department_id=%s,routing_status=%s,
                       routing_reason=%s,title=coalesce(%s,title),description=coalesce(%s,description),
                       category=CASE WHEN %s THEN %s ELSE category END,
                       subcategory=CASE WHEN %s THEN %s ELSE subcategory END,
                       updated_at=clock_timestamp() WHERE ticket_id=%s""",
                    (
                        outcome.location_id,
                        outcome.department_id,
                        routing_status,
                        outcome.unresolved_reason,
                        intake.title if intake else None,
                        intake.summary if intake else None,
                        intake is not None,
                        intake.category if intake else None,
                        intake is not None,
                        intake.subcategory if intake else None,
                        scope.ticket_id,
                    ),
                )
                await conn.execute(
                    """INSERT INTO grp.ticket_activity
                       (ticket_id,activity_type,performed_by_type,description,visibility,created_at)
                       VALUES (%s,%s,'SYSTEM',%s,'CITIZEN',clock_timestamp())""",
                    (
                        scope.ticket_id,
                        "ASSIGNED" if assignment_id else "ROUTING_PENDING",
                        "Grievance assigned"
                        if assignment_id
                        else "Grievance requires further routing",
                    ),
                )
                await conn.execute(
                    """INSERT INTO grp_audit.audit_events
                       (actor_type,action,entity_type,entity_id,outcome,created_at)
                       VALUES ('SYSTEM','AI_ROUTING','TICKET',%s,'SUCCESS',clock_timestamp())""",
                    (str(scope.ticket_id),),
                )
                result = {
                    "operation_id": str(outcome.operation_id),
                    "digest": digest,
                    "assignment_id": assignment_id,
                    "routing_status": routing_status,
                    "location_source": geography.source if geography else None,
                    "location_evidence": geography.evidence if geography else None,
                }
                cur = await conn.execute(
                    """UPDATE grp.ai_agent_executions SET status='COMPLETED',completed_at=clock_timestamp(),
                       decision_summary='Routing outcome persisted' WHERE execution_id=%s AND run_id=%s
                       AND agent_name='supervisor' AND status='RUNNING' RETURNING execution_id""",
                    (uuid5(scope.run_id, "supervisor-root"), scope.run_id),
                )
                if not await cur.fetchone():
                    raise RoutingConflict("Supervisor execution is unavailable")
                cur = await conn.execute(
                    """UPDATE grp.ai_runs SET status='COMPLETED',output_data=%s,lease_owner=NULL,
                       lease_token=NULL,lease_until=NULL,completed_at=clock_timestamp(),updated_at=clock_timestamp()
                       WHERE run_id=%s AND ticket_id=%s AND status='RUNNING' AND lease_owner=%s
                         AND lease_token=%s AND lease_until>clock_timestamp() RETURNING run_id""",
                    (
                        Jsonb(result),
                        scope.run_id,
                        scope.ticket_id,
                        scope.lease_owner,
                        scope.lease_token,
                    ),
                )
                if not await cur.fetchone():
                    raise RoutingConflict("Run ownership is unavailable")
                return result
