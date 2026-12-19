"""Shared provider and scoped-tool mechanics for checkpointed specialist graphs."""

import hashlib
import hmac
import json
from typing import TypedDict

from grp_app.agents.investigation import minimize_grievance_text
from grp_app.db.repositories.discovery import grievance_context_is_current
from grp_app.providers.openrouter import (
    CertifiedFinding,
    PrivacyDenied,
    ProviderFailure,
    ProviderResult,
)
from grp_app.tools.registry import ToolDenied


class InvestigationState(TypedDict, total=False):
    binding: str
    messages: list[dict]
    calls: int
    tool_calls_used: int
    corrections: int
    force_final: bool
    pending: list[dict]
    output: dict | None
    observed: dict[str, list[int]]
    usage: list[dict]
    finding: dict
    metadata: dict


class InvestigationDriver:
    def __init__(self, agent, context, scope, prior, budget, observe):
        self.agent, self.context, self.scope, self.prior, self.budget, self.observe = (
            agent,
            context,
            scope,
            prior,
            budget,
            observe,
        )
        self.policy = agent.provider.policy
        self.tools = agent.tools.for_agent(agent.name, scope, agent.max_tool_calls)
        if self.tools.names() != agent.permitted_tools:
            raise PrivacyDenied("Agent tool declaration does not match enforced permissions")

    def _binding(self) -> str:
        material = json.dumps(
            {
                "run_id": str(self.scope.run_id),
                "ticket_id": self.scope.ticket_id,
                "agent": self.agent.name,
                "content": self.context.transcript or self.context.source_text,
                "prior_signatures": [finding.signature for finding in self.prior],
            },
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        return hashlib.sha256(material).hexdigest()

    async def _assert_current(self, state: InvestigationState | None = None):
        self.policy._check(self.context)
        if self.context.transcript is not None:
            self.policy.verify_transcript(self.context)
        elif self.context.transcript_signature is not None:
            raise PrivacyDenied("External content is not authorized")
        for finding in self.prior:
            self.policy.verify_finding(self.context, finding)
        if state is not None and not hmac.compare_digest(state.get("binding", ""), self._binding()):
            raise PrivacyDenied("Checkpoint context no longer matches the grievance")
        async with self.tools.pool.connection() as conn:
            if not await grievance_context_is_current(conn, self.scope, self.context):
                raise PrivacyDenied("External content is not authorized")

    async def prepare(self, state: InvestigationState):
        await self._assert_current()
        previous = []
        for finding in self.prior:
            self.policy.verify_finding(self.context, finding)
            previous.append({"agent": finding.agent, "result": json.loads(finding.content)})
        if len(previous) > 10:
            raise PrivacyDenied("External content is not authorized")
        prompt = self.agent.instructions()
        if not prompt or len(prompt) > 12000:
            raise ProviderFailure("Agent instructions are unavailable")
        messages = [
            {"role": "system", "content": prompt},
            {
                "role": "user",
                "content": minimize_grievance_text(
                    self.context.transcript or self.context.source_text
                ),
            },
        ]
        if previous:
            messages.append(
                {
                    "role": "user",
                    "content": minimize_grievance_text(
                        json.dumps({"prior_findings": previous}, ensure_ascii=False)
                    ),
                }
            )
        return {
            "binding": self._binding(),
            "messages": messages,
            "calls": 0,
            "tool_calls_used": 0,
            "corrections": 0,
            "force_final": False,
            "pending": [],
            "output": None,
            "observed": {"locations": [], "departments": [], "employees": []},
            "usage": [],
        }

    async def reason(self, state: InvestigationState):
        await self._assert_current(state)
        calls = state["calls"]
        if calls >= 10:
            raise ProviderFailure("Agent model-call limit exceeded")
        final = calls >= 9 or state["force_final"]
        messages = list(state["messages"])
        if final:
            messages.append(
                {
                    "role": "system",
                    "content": "This is the final model call. Return the requested schema using only established evidence; report unresolved when insufficient.",
                }
            )
        try:
            result = await self.agent.provider._reason(
                messages,
                self.budget,
                output_type=self.agent.output_type,
                tools=None if final else (self.tools.definitions() or None),
            )
        except ProviderFailure as exc:
            if (
                str(exc) != "AI provider returned an invalid response"
                or state["corrections"] >= 2
                or calls >= 9
            ):
                raise
            messages.append(
                {
                    "role": "system",
                    "content": "The previous response did not match the schema or tool interface. Correct it using established evidence.",
                }
            )
            return {
                "messages": messages,
                "calls": calls + 1,
                "corrections": state["corrections"] + 1,
                "pending": [],
                "output": None,
            }
        usage = [
            *state["usage"],
            {
                "model": result.model,
                "provider": result.provider,
                "input_tokens": result.input_tokens,
                "output_tokens": result.output_tokens,
                "cost": result.cost,
            },
        ]
        if result.output is not None:
            return {
                "calls": calls + 1,
                "usage": usage,
                "messages": messages,
                "output": result.output.model_dump(mode="json"),
                "pending": [],
            }
        if not result.tool_calls:
            raise ProviderFailure("AI provider returned an invalid response")
        pending = [
            {"id": item.call_id, "name": item.name, "arguments": item.arguments}
            for item in result.tool_calls
        ]
        messages.append(
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": item["id"],
                        "type": "function",
                        "function": {
                            "name": item["name"],
                            "arguments": json.dumps(item["arguments"], ensure_ascii=False),
                        },
                    }
                    for item in pending
                ],
            }
        )
        return {
            "calls": calls + 1,
            "usage": usage,
            "messages": messages,
            "pending": pending,
            "output": None,
        }

    async def execute_tools(self, state: InvestigationState):
        await self._assert_current(state)
        messages = list(state["messages"])
        observed = {k: list(v) for k, v in state["observed"].items()}
        self.tools.calls = state["tool_calls_used"]
        force_final = state["force_final"]
        for item in state["pending"]:
            try:
                value = await self.tools.invoke(item["name"], item["arguments"])
            except (ToolDenied, ValueError) as exc:
                if str(exc) in {"Tool access is not permitted", "Run ownership is unavailable"}:
                    raise ProviderFailure("Agent tool request was rejected") from None
                if str(exc) == "Tool-call limit exceeded":
                    force_final = True
                value = {"error": "Tool request could not be used; adjust the investigation."}
            self.observe(item["name"], value, observed)
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": item["id"],
                    "content": json.dumps(value, ensure_ascii=False, default=str),
                }
            )
        return {
            "messages": messages,
            "observed": observed,
            "pending": [],
            "tool_calls_used": self.tools.calls,
            "force_final": force_final,
        }

    async def validate(self, state: InvestigationState):
        await self._assert_current(state)
        result = self.agent.output_type.model_validate(state["output"], strict=True)
        evidence = {key: sorted(set(values)) for key, values in state["observed"].items()}
        content = result.model_dump_json()
        signature = self.policy._finding_signature(self.context, self.agent.name, content, evidence)
        usage = state["usage"]

        def same(name):
            values = {item[name] for item in usage}
            return next(iter(values)) if len(values) == 1 else None

        def total(name):
            values = [item[name] for item in usage]
            return (
                sum(values)
                if len(usage) == state["calls"] and all(v is not None for v in values)
                else None
            )

        return {
            "finding": {
                "agent": self.agent.name,
                "content": content,
                "signature": signature,
                "evidence": evidence,
            },
            "metadata": {
                "model": same("model"),
                "provider": same("provider"),
                "input_tokens": total("input_tokens"),
                "output_tokens": total("output_tokens"),
                "cost": total("cost"),
            },
        }

    def unpack(self, state: InvestigationState):
        f = state["finding"]
        m = state["metadata"]
        finding = CertifiedFinding(f["agent"], f["content"], f["signature"], f["evidence"])
        self.policy.verify_finding(self.context, finding)
        output = self.agent.output_type.model_validate(state["output"], strict=True)
        return finding, ProviderResult(
            output, (), m["model"], m["provider"], m["input_tokens"], m["output_tokens"], m["cost"]
        )


def record_fields(value, observed, fields):
    if isinstance(value, list):
        for item in value:
            record_fields(item, observed, fields)
    elif isinstance(value, dict):
        for key, item in value.items():
            if key in fields and type(item) is int and item > 0:
                observed[fields[key]].append(item)
            if isinstance(item, (list, dict)):
                record_fields(item, observed, fields)
