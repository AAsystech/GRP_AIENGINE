"""Agent investigation: scoped tools, bounded model interaction and signed evidence."""

import json
import logging
import re

from pydantic import BaseModel

from grp_app.providers.openrouter import (
    CallBudget,
    CertifiedFinding,
    ProviderFailure,
    ProviderResult,
    PrivacyDenied,
    GrievanceContext,
    EvidencePolicy,
)

logger = logging.getLogger("uvicorn.error")


def minimize_grievance_text(text: str) -> str:
    """Remove recognizable contact details and labeled secrets from model context."""
    text = re.sub(r"(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", "[email removed]", text)
    text = re.sub(r"(?<!\w)(?:\+?\d[\d ()-]{7,}\d)(?!\w)", "[phone removed]", text)
    text = re.sub(
        r"(?i)\b(otp|password|passcode|session[_ -]?token|api[_ -]?key|secret)(?:\s*[:=]\s*|\s+)\S+",
        r"\1: [removed]",
        text,
    )
    return text


class AgentInvestigator:
    def __init__(self, provider):
        self.policy = provider.policy
        self._reason = provider._reason

    async def investigate(
        self,
        context: GrievanceContext,
        agent: str,
        tools,
        prior: list[CertifiedFinding],
        budget: CallBudget,
        output_type: type[BaseModel],
        *,
        instructions: str | None = None,
    ) -> tuple[CertifiedFinding, ProviderResult]:
        """Build a bounded conversation solely from certified results and scoped tools."""
        from grp_app.tools.registry import AgentTools, ToolDenied
        from grp_app.db.repositories.discovery import grievance_context_is_current
        from grp_app.agents.registry import AGENTS

        definition = next((item for item in AGENTS if item.name == agent), None)

        if not isinstance(self.policy, EvidencePolicy):
            raise PrivacyDenied("External content is not authorized")
        self.policy._check(context)
        if context.transcript is not None:
            self.policy.verify_transcript(context)
        elif context.transcript_signature is not None:
            raise PrivacyDenied("External content is not authorized")
        if (
            type(tools) is not AgentTools
            or tools.agent != agent
            or tools.context.run_id != context.run_id
            or tools.context.ticket_id != context.ticket_id
            or definition is None
            or len(prior) > 10
        ):
            raise PrivacyDenied("External content is not authorized")
        async with tools.pool.connection() as conn:
            if not await grievance_context_is_current(conn, tools.context, context):
                raise PrivacyDenied("External content is not authorized")
        previous = []
        for finding in prior:
            self.policy.verify_finding(context, finding)
            try:
                previous.append({"agent": finding.agent, "result": json.loads(finding.content)})
            except (ValueError, TypeError):
                raise PrivacyDenied("External content is not authorized") from None
        if instructions is None:
            instructions = definition.instructions()
        prompt = instructions
        if not prompt or len(prompt) > 12000:
            raise ProviderFailure("Agent instructions are unavailable")
        messages = [
            {"role": "system", "content": prompt},
            {
                "role": "user",
                "content": minimize_grievance_text(context.transcript or context.source_text),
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
        definitions = tools.definitions()

        class InvocationBudget:
            def __init__(self):
                self.calls = 0

            async def consume(self):
                self.calls += 1
                if self.calls > 10:
                    raise ProviderFailure("Agent model-call limit exceeded")
                await budget.consume()

        local_budget = InvocationBudget()
        responses = []
        corrections = 0
        force_final = False
        observed = {"locations": [], "departments": [], "employees": []}

        while True:
            final_call = local_budget.calls >= 9 or force_final
            if final_call:
                messages.append(
                    {
                        "role": "system",
                        "content": "This is the final model call for this investigation. Return the requested schema using only evidence already obtained; if evidence is insufficient, report an unresolved outcome.",
                    }
                )
            try:
                result = await self._reason(
                    messages,
                    local_budget,
                    output_type=output_type,
                    tools=None if final_call else (definitions or None),
                )
            except ProviderFailure as exc:
                if (
                    str(exc) != "AI provider returned an invalid response"
                    or corrections >= 2
                    or local_budget.calls >= 10
                ):
                    raise
                corrections += 1
                messages.append(
                    {
                        "role": "system",
                        "content": "The previous response did not match the requested schema or tool interface. Correct it using only established evidence.",
                    }
                )
                continue
            responses.append(result)
            if result.output is not None:
                content = result.output.model_dump_json()
                evidence = {key: sorted(set(values)) for key, values in observed.items()}
                signature = self.policy._finding_signature(context, agent, content, evidence)

                def total(name):
                    values = [getattr(item, name) for item in responses]
                    return (
                        sum(values)
                        if local_budget.calls == len(responses)
                        and all(value is not None for value in values)
                        else None
                    )

                models = {item.model for item in responses}
                providers = {item.provider for item in responses}
                combined = ProviderResult(
                    result.output,
                    (),
                    next(iter(models)) if len(models) == 1 else None,
                    next(iter(providers)) if len(providers) == 1 else None,
                    total("input_tokens"),
                    total("output_tokens"),
                    total("cost"),
                )
                return CertifiedFinding(agent, content, signature, evidence), combined
            calls = result.tool_calls
            if not calls:
                raise ProviderFailure("AI provider returned an invalid response")
            messages.append(
                {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": call.call_id,
                            "type": "function",
                            "function": {
                                "name": call.name,
                                "arguments": json.dumps(call.arguments, ensure_ascii=False),
                            },
                        }
                        for call in calls
                    ],
                }
            )
            for call in calls:
                try:
                    value = await tools.invoke(call.name, call.arguments)
                except (ToolDenied, ValueError) as exc:
                    categories = {
                        "Tool-call limit exceeded": "limit",
                        "Tool access is not permitted": "permission",
                        "Invalid tool arguments": "arguments",
                        "Run ownership is unavailable": "lease",
                        "Tool result exceeds the permitted size": "size",
                    }
                    category = categories.get(str(exc), "rejected")
                    logger.warning(
                        "agent_tool agent=%s tool=%s category=%s",
                        agent,
                        call.name,
                        category,
                    )
                    if category in {"permission", "lease"}:
                        raise ProviderFailure("Agent tool request was rejected") from None
                    if category == "limit":
                        force_final = True
                    value = {"error": "Tool request could not be used; adjust the investigation."}
                definition.observe(call.name, value, observed)
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.call_id,
                        "content": json.dumps(value, ensure_ascii=False, default=str),
                    }
                )
