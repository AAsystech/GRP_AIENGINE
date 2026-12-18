"""Run-scoped dynamic Supervisor graph and deterministic finalization."""

import asyncio
import hashlib
import json
from dataclasses import replace
from typing import TypedDict
from uuid import UUID, uuid5

from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError

from grp_app.agents.registry import (
    GeographyResult,
    IntakeResult,
    RoutingResult,
    SupervisorDecision,
)
from grp_app.db.repositories.executions import DurableBudget, ExecutionHistory
from grp_app.db.repositories.routing import RoutingOutcome
from grp_app.db.repositories.transcription import store_transcript
from grp_app.providers.openrouter import (
    CertifiedFinding,
    PrivacyDenied,
    ProviderFailure,
    SyntheticContext,
    GrievanceContext,
    GrievancePolicy,
    SYNTHETIC_TEXT,
)


class WorkflowState(TypedDict, total=False):
    step: int
    findings: list[dict]
    decision: dict
    route_execution_id: str
    outcome: dict | None
    intake: dict
    geography: dict


class SpecialistState(TypedDict, total=False):
    step: int
    agent: str
    findings: list[dict]
    output: dict
    execution_id: str


def unpack(item):
    return CertifiedFinding(
        item["agent"], item["content"], item["signature"], item.get("evidence", {})
    )


def pack(finding):
    return {
        "agent": finding.agent,
        "content": finding.content,
        "signature": finding.signature,
        "evidence": finding.evidence,
    }


class SupervisorExecutor:
    def __init__(self, pool, policy, registry, routing, storage=None):
        self.pool, self.policy, self.registry, self.routing, self.storage = (
            pool,
            policy,
            registry,
            routing,
            storage,
        )

    @property
    def ready(self) -> bool:
        return self.registry.provider.configured

    async def _context(self, scope, budget, saver):
        if isinstance(self.policy, GrievancePolicy):
            return await self._grievance_context(scope, budget, saver)
        async with self.pool.connection() as conn:
            cur = await conn.execute(
                """SELECT t.created_by_user_id,t.raw_text,t.input_mode,t.input_language,
                          r.input_data->'synthetic_fixture' AS marker,
                          r.input_data->'transcript'->>'signature' AS transcript_signature,
                          (SELECT count(*) FROM grp.ticket_attachments a WHERE a.ticket_id=t.ticket_id AND a.attachment_type='AUDIO') AS audio_count,
                          (SELECT a.file_url FROM grp.ticket_attachments a WHERE a.ticket_id=t.ticket_id
                           AND a.attachment_type='AUDIO' AND a.file_type IN ('audio/wav','audio/webm','audio/mp4','audio/mpeg')
                           AND a.uploaded_by_user_id=t.created_by_user_id LIMIT 1) AS audio_key,
                          (SELECT a.file_type FROM grp.ticket_attachments a WHERE a.ticket_id=t.ticket_id
                           AND a.attachment_type='AUDIO' AND a.file_type IN ('audio/wav','audio/webm','audio/mp4','audio/mpeg')
                           AND a.uploaded_by_user_id=t.created_by_user_id LIMIT 1) AS audio_type
                   FROM grp.ai_runs r JOIN grp.tickets t ON t.ticket_id=r.ticket_id
                   WHERE r.run_id=%s AND r.ticket_id=%s AND r.status='RUNNING'
                     AND r.lease_owner=%s AND r.lease_token=%s AND r.lease_until>clock_timestamp()
                     AND r.initiated_by_user_id=t.created_by_user_id AND t.input_mode IN ('TEXT','VOICE')""",
                (scope.run_id, scope.ticket_id, scope.lease_owner, scope.lease_token),
            )
            row = await cur.fetchone()
        if (
            not row
            or not isinstance(row["marker"], dict)
            or set(row["marker"]) != {"fixture_id", "signature"}
        ):
            raise PrivacyDenied("External content is not authorized")
        fixture_id = row["marker"]["fixture_id"]
        source = row["raw_text"] if row["input_mode"] == "TEXT" else SYNTHETIC_TEXT.get(fixture_id)
        context = SyntheticContext(
            scope.run_id,
            scope.ticket_id,
            row["created_by_user_id"],
            fixture_id,
            row["marker"]["signature"],
            source,
        )
        self.policy._check(context)
        if row["input_mode"] == "VOICE":
            if not self.storage or row["audio_count"] != 1 or not row["audio_key"]:
                raise ProviderFailure("Synthetic audio is unavailable")
            audio = await asyncio.to_thread(self.storage.read, row["audio_key"])
            self.policy.assert_audio_allowed(context, audio)
            if row["raw_text"] is None:
                audio_format = {
                    "audio/wav": "wav",
                    "audio/webm": "webm",
                    "audio/mp4": "m4a",
                    "audio/mpeg": "mp3",
                }.get(row["audio_type"])
                if not audio_format:
                    raise ProviderFailure("Synthetic audio is unavailable")
                transcript = await self.registry.provider.transcribe(
                    context, audio, audio_format, row["input_language"], budget
                )
                if not transcript.signature:
                    raise ProviderFailure("Transcription provenance is unavailable")
                context = replace(
                    context, transcript=transcript.text, transcript_signature=transcript.signature
                )
                await store_transcript(
                    self.pool, scope, saver, context, row["audio_key"], transcript
                )
            else:
                context = replace(
                    context,
                    transcript=row["raw_text"],
                    transcript_signature=row["transcript_signature"],
                )
            self.policy.verify_transcript(context)
        return context

    async def _grievance_context(self, scope, budget, saver):
        async with self.pool.connection() as conn:
            cur = await conn.execute(
                """SELECT t.created_by_user_id,t.raw_text,t.input_mode,t.input_language,
                          r.input_data->'transcript'->>'signature' AS transcript_signature,
                          (SELECT count(*) FROM grp.ticket_attachments a WHERE a.ticket_id=t.ticket_id AND a.attachment_type='AUDIO') AS audio_count,
                          (SELECT a.file_url FROM grp.ticket_attachments a WHERE a.ticket_id=t.ticket_id
                           AND a.attachment_type='AUDIO' AND a.file_type IN ('audio/wav','audio/webm','audio/mp4','audio/mpeg')
                           AND a.uploaded_by_user_id=t.created_by_user_id LIMIT 1) AS audio_key,
                          (SELECT a.file_type FROM grp.ticket_attachments a WHERE a.ticket_id=t.ticket_id
                           AND a.attachment_type='AUDIO' AND a.file_type IN ('audio/wav','audio/webm','audio/mp4','audio/mpeg')
                           AND a.uploaded_by_user_id=t.created_by_user_id LIMIT 1) AS audio_type
                   FROM grp.ai_runs r JOIN grp.tickets t ON t.ticket_id=r.ticket_id
                   WHERE r.run_id=%s AND r.ticket_id=%s AND r.status='RUNNING'
                     AND r.lease_owner=%s AND r.lease_token=%s AND r.lease_until>clock_timestamp()
                     AND r.initiated_by_user_id=t.created_by_user_id AND t.input_mode IN ('TEXT','VOICE')
                     AND r.input_data->'external_ai_consent'='true'::jsonb""",
                (scope.run_id, scope.ticket_id, scope.lease_owner, scope.lease_token),
            )
            row = await cur.fetchone()
        if not row:
            raise PrivacyDenied("External content is not authorized")
        if row["input_mode"] == "TEXT":
            context = GrievanceContext(
                scope.run_id, scope.ticket_id, row["created_by_user_id"], row["raw_text"]
            )
            self.policy._check(context)
            return context
        if not self.storage or row["audio_count"] != 1 or not row["audio_key"]:
            raise ProviderFailure("Grievance audio is unavailable")
        audio = await asyncio.to_thread(self.storage.read, row["audio_key"])
        context = GrievanceContext(
            scope.run_id,
            scope.ticket_id,
            row["created_by_user_id"],
            "",
            hashlib.sha256(audio).hexdigest(),
        )
        self.policy.assert_audio_allowed(context, audio)
        if row["raw_text"] is None:
            audio_format = {
                "audio/wav": "wav",
                "audio/webm": "webm",
                "audio/mp4": "m4a",
                "audio/mpeg": "mp3",
            }.get(row["audio_type"])
            if not audio_format:
                raise ProviderFailure("Grievance audio is unavailable")
            transcript = await self.registry.provider.transcribe(
                context, audio, audio_format, row["input_language"], budget
            )
            if not transcript.signature:
                raise ProviderFailure("Transcription provenance is unavailable")
            context = replace(
                context, transcript=transcript.text, transcript_signature=transcript.signature
            )
            await store_transcript(self.pool, scope, saver, context, row["audio_key"], transcript)
        else:
            context = replace(
                context,
                transcript=row["raw_text"],
                transcript_signature=row["transcript_signature"],
            )
        self.policy.verify_transcript(context)
        return context

    async def __call__(self, scope, saver):
        history = ExecutionHistory(self.pool, scope, saver)
        budget = DurableBudget(self.pool, scope, saver)
        await history.start(history.parent_id, "supervisor")
        context = await self._context(scope, budget, saver)

        async def invoke(agent, execution_id, prior):
            cached = await history.start(execution_id, agent, parent_id=history.parent_id)
            if cached is not None:
                self.policy.verify_finding(context, cached)
                return cached
            finding, result = await self.registry.invoke(agent, context, scope, prior, budget)
            await history.finish(execution_id, finding, result)
            return finding

        async def specialist(state: SpecialistState):
            agent = state["agent"]
            execution_id = uuid5(scope.run_id, f"specialist:{state['step']}:{agent}")
            previous = [unpack(item) for item in state.get("findings", [])[-10:]]
            finding = await invoke(agent, execution_id, previous)
            return {"output": pack(finding), "execution_id": str(execution_id)}

        specialist_builder = StateGraph(SpecialistState)
        specialist_builder.add_node("investigate", specialist)
        specialist_builder.add_edge(START, "investigate")
        specialist_builder.add_edge("investigate", END)
        # Inherit the parent saver with per-invocation, rather than persistent
        # shared-thread, specialist state.
        specialist_graph = specialist_builder.compile()

        async def decide(state: WorkflowState):
            step = state.get("step", 0)
            if step >= 10:
                raise ProviderFailure("Supervisor delegation limit exceeded")
            previous = [unpack(item) for item in state.get("findings", [])[-10:]]
            execution_id = uuid5(scope.run_id, f"supervisor-decision:{step}")
            finding = await invoke("supervisor", execution_id, previous)
            decision = SupervisorDecision.model_validate_json(finding.content, strict=True)
            return {
                "step": step + 1,
                "decision": {"finding": pack(finding), "action": decision.next_action},
            }

        async def delegate(state: WorkflowState):
            action = state["decision"]["action"]
            prior = [*state.get("findings", []), state["decision"]["finding"]]
            result = await specialist_graph.ainvoke(
                {"agent": action, "step": state["step"], "findings": prior}
            )
            updates = {"findings": [*state.get("findings", []), result["output"]]}
            if action == "routing_assignment":
                updates["route_execution_id"] = result["execution_id"]
            return updates

        def finalize(state: WorkflowState):
            findings = [unpack(item) for item in state.get("findings", [])]
            for finding in findings:
                self.policy.verify_finding(context, finding)
            try:
                geography = next((f for f in reversed(findings) if f.agent == "geography"), None)
                routing = next(
                    (f for f in reversed(findings) if f.agent == "routing_assignment"), None
                )
                intake = next(
                    (f for f in reversed(findings) if f.agent == "grievance_intake"), None
                )
                if (
                    not geography
                    or not routing
                    or not intake
                    or not state.get("route_execution_id")
                ):
                    raise ValueError("Missing specialist evidence")
                location = GeographyResult.model_validate_json(geography.content, strict=True)
                intake_result = IntakeResult.model_validate_json(intake.content, strict=True)
                route = RoutingResult.model_validate_json(routing.content, strict=True)
                if (
                    (location.source == "unresolved") != (location.location_id is None)
                    or (
                        intake_result.explicit_location
                        and location.source == "registered_assumption"
                    )
                    or (
                        state["decision"]["action"] == "unresolved"
                        and route.employee_id is not None
                    )
                ):
                    raise ValueError("Inconsistent specialist evidence")
                if (
                    location.location_id is not None
                    and location.location_id not in geography.evidence.get("locations", [])
                ):
                    raise ValueError("Unobserved location")
                if (
                    route.department_id is not None
                    and route.department_id not in routing.evidence.get("departments", [])
                ):
                    raise ValueError("Unobserved department")
                if route.employee_id is not None and route.employee_id not in routing.evidence.get(
                    "employees", []
                ):
                    raise ValueError("Unobserved employee")
                # A specialist may decline to route on a registered-address assumption.
                # Keep the assumption as evidence, but do not persist it as the incident.
                selected_location = (
                    None
                    if location.source == "registered_assumption"
                    and route.unresolved_reason == "LOCATION_UNRESOLVED"
                    else location.location_id
                )
                outcome = RoutingOutcome(
                    operation_id=uuid5(scope.run_id, "routing-finalize"),
                    location_id=selected_location,
                    department_id=route.department_id,
                    employee_id=route.employee_id,
                    unresolved_reason=route.unresolved_reason,
                    rationale=route.rationale,
                )
                return {
                    "outcome": outcome.model_dump(mode="json"),
                    "intake": intake_result.model_dump(mode="json"),
                    "geography": location.model_dump(mode="json"),
                }
            except (ValueError, TypeError, ValidationError):
                missing = [
                    agent
                    for agent, finding in (
                        ("grievance_intake", intake),
                        ("geography", geography),
                        ("routing_assignment", routing),
                    )
                    if finding is None
                ]
                detail = (
                    "Missing specialist findings: " + ", ".join(missing) + ". Delegate them, "
                    "including routing_assignment for an unresolved outcome."
                    if missing
                    else "Specialist evidence is inconsistent or unobserved; investigate before finalizing."
                )
                content = json.dumps({"system_feedback": detail})
                feedback = CertifiedFinding(
                    "supervisor",
                    content,
                    self.policy._finding_signature(context, "supervisor", content),
                )
                return {"outcome": None, "findings": [*state.get("findings", []), pack(feedback)]}

        def next_action(state: WorkflowState):
            return (
                "finish"
                if state["decision"]["action"] in {"finalize", "unresolved"}
                else "delegate"
            )

        builder = StateGraph(WorkflowState)
        builder.add_node("decide", decide)
        builder.add_node("delegate", delegate)
        builder.add_node("finalize", finalize)
        builder.add_edge(START, "decide")
        builder.add_conditional_edges(
            "decide", next_action, {"delegate": "delegate", "finish": "finalize"}
        )
        builder.add_edge("delegate", "decide")
        builder.add_conditional_edges(
            "finalize",
            lambda state: "done" if state.get("outcome") else "retry",
            {"done": END, "retry": "decide"},
        )
        graph = builder.compile(checkpointer=saver)
        config = {"configurable": {"thread_id": str(scope.run_id)}, "recursion_limit": 60}
        snapshot = await graph.aget_state(config)
        if snapshot.values:
            result = (
                await graph.ainvoke(None, config, durability="sync")
                if snapshot.next
                else snapshot.values
            )
        else:
            result = await graph.ainvoke({"step": 0, "findings": []}, config, durability="sync")
        if not result.get("outcome") or not result.get("route_execution_id"):
            raise ProviderFailure("Supervisor outcome is unavailable")
        outcome = RoutingOutcome.model_validate_json(json.dumps(result["outcome"]), strict=True)
        await self.routing.persist(
            scope,
            outcome,
            UUID(result["route_execution_id"]),
            intake=IntakeResult.model_validate(result["intake"], strict=True),
            geography=GeographyResult.model_validate(result["geography"], strict=True),
            guard=saver,
        )
        return "completed"
