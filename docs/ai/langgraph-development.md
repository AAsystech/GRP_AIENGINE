# LangGraph and agent development guide

FastAPI and deterministic application services own authorization, consent, policy checks, audit, database writes and side effects. LangGraph agents produce bounded recommendations; they do not grant access or make government decisions.

## Active grievance architecture

```text
Citizen UI --one submit--> FastAPI --> PostgreSQL grievance + outbox
                                           |
                                  lease-based worker
                                           |
                                LangGraph Supervisor
                    +----------------------+--------------------+
                    |                      |                    |
            grievance_intake            geography       routing_assignment
                                                               |
                                                    resolution_planning
                                                               |
                                         deterministic assignment transaction
```

The owner-directed design is recorded in ADR-013. A submission returns its durable reference before asynchronous processing. A lack of external-AI consent or an applicable privacy approval must still preserve the grievance and leave a truthful internal pending/review state. Never send ordinary grievance content to a provider based only on the local synthetic-smoke setting.

## Agent package convention

```text
grp_app/agents/
  contracts.py                 typed global and specialist inputs/outputs
  registry.py                  explicit trusted agent implementations
  registry_core.py             cards, schema and capability validation
  workflow.py                  bounded Supervisor orchestration
  supervisor/{agent.py,agent_card.json,SKILL.md,prompts/system.md}
  grievance_intake/{agent.py,agent_card.json,SKILL.md,prompts/system.md}
  geography/{agent.py,agent_card.json,SKILL.md,prompts/system.md}
  routing_assignment/{agent.py,agent_card.json,SKILL.md,prompts/system.md}
  resolution_planning/{agent.py,agent_card.json,SKILL.md,prompts/system.md}
grp_app/tools/registry.py       shared capability-limited tool registry
grp_app/tools/grievance.py      bounded grievance workflow tools
grp_app/workers/grievance_worker.py  durable PostgreSQL outbox worker
```

The AI Supervisor is an orchestration agent and is distinct from the human Supervisor application role. It selects/coordinates registered specialists through typed inputs and structured outputs. It cannot emit executable Python names, perform arbitrary SQL, choose a non-registered tool, or bypass a required deterministic check. Registry initialization rejects invalid/duplicate cards, unsupported capabilities, schemas and unregistered tools. The shared tool registry gives each agent only its allowlisted capabilities. A model-selected identifier is accepted only if it matches a bounded candidate set and is revalidated for current authorization and eligibility before persistence.

Global state carries only the workflow/correlation identifiers, required/completed specialists, bounded execution counts and sanitized results. Specialist-local state is typed and limited to that agent's request and relevant candidate data. Do not put credentials, session tokens, whole contact records, raw audio or unbounded grievance history into state. Model/provider clients are injected through the common provider adapter; do not construct a new provider client inside an agent.

## Agent responsibilities

- **Supervisor (`supervisor`):** bounded delegation plan and result coordination. It does not make authorization or assignment decisions.
- **Grievance Intake (`grievance_intake`):** understand the original text or authorized transcription and return structured subject, summary, category and location wording. No citizen-facing clarification is permitted in the primary flow.
- **Geography (`geography`):** compare location wording with a bounded PostgreSQL geography candidate list and report a candidate/provenance recommendation. Deterministic code verifies the actual relationship; fallback uses the registered address or remains unresolved.
- **Routing & Assignment (`routing_assignment`):** recommend a department/designation/eligible candidate from approved references. The transaction independently verifies jurisdiction, role, status, workload and active membership.
- **Resolution Planning (`resolution_planning`):** propose bounded activities and evidence requirements for human review. A plan cannot approve itself or change official case status.

Future extension points are Monitoring, Escalation, Communication, Resolution Verification, Analytics and Administration agents. Do not create empty packages. Add one only when an approved working capability is in scope.

## Shared tools and database boundary

Register a tool once in `grp_app/tools/registry.py`, including its input/output schema, supported capabilities, execution limits and permission checks. Tests must prove a caller cannot resolve or invoke an unregistered tool or use a capability outside its agent allowlist. Tools expose small authorized operations, not an arbitrary query executor. Do not duplicate a tool in each agent package.

PostgreSQL/Liquibase is the schema owner. Graph nodes cannot issue domain SQL or mutate domain tables. The API/outbox and deterministic service functions own transactions, security-definer access, audit context, idempotency and record creation. Add database changes only as a new Liquibase changeset in `GRP_DB/changelog/` plus the master changelog; never rewrite an applied changeset. Include fresh, populated-upgrade, repeat, least-privilege, audit rollback and concurrency checks where applicable.

## Durable execution and recovery

`grp_app/workers/grievance_worker.py` claims the `CASE_PROCESSING` outbox job with a database lease, processes one bounded case, and completes or releases the lease for retry/recovery. The API persists the grievance/outbox before returning; in-process background work is not the sole delivery mechanism. Start the independent worker from AIENGINE with `./start-worker.ps1`; worker status is exposed at `/health/workers`. Do not launch multiple ad-hoc workers outside the supported lease lifecycle. Processing and assignment must be idempotent; retries cannot create duplicate cases, active assignments, assessments or messages.

There is no LangGraph durable checkpointer for grievance content. Durability is provided by the PostgreSQL grievance and outbox records and bounded worker retry state. Do not add raw complaint checkpoints until approved privacy/retention policy, server-bound actor identity, expiry/deletion, cross-user isolation and idempotent resume behavior have been designed and tested.

## Legacy graph package

`grp_app/ai/` retains the earlier typed intake, speech and recommendation graphs for compatibility and bounded non-primary endpoints. `grp_app/intake_ai.py` is a compatibility facade. The old understanding/clarification UI is not part of the one-submit citizen route. Its graph conventions remain: `schemas.py` validates model output, `states.py` defines typed local state, `prompts/` contains versioned instructions, `nodes/` uses injected providers/references, and `graphs/` composes bounded transitions. Do not create a second implementation of the same primary grievance workflow.

## Adding an agent, tool or subgraph

1. Obtain an approved scope and add the requirement, ADR/spec/task and measurable acceptance checks.
2. Define strict Pydantic input/output contracts with size, enum and candidate-ID bounds.
3. Add one trusted implementation and machine-readable card, then add its skill and runtime prompt. Keep model input clearly delimited as untrusted data.
4. Register it explicitly; validate cards/capabilities/tool names during app startup. Do not import arbitrary Python modules from model/card text.
5. If it needs an internal multi-step process, compose a bounded LangGraph subgraph using typed state and explicit transitions. Set model/tool/delegation/time/size/retry limits.
6. Add isolated synthetic tests for valid/invalid output, permissions, provider failure and bounded execution; add database tests separately for authorization/audit/transaction behavior.
7. Update `docs/architecture.md`, relevant ADR/spec/tasks/verification, `AGENTS.md`, OpenAPI/frontend types and shared mirrors as applicable.
8. Verify the citizen UI against `GRP_UI/docs/prototype/index.html` with the existing Playwright comparison scripts; do not alter the prototype to conceal a difference.

## Tests and privacy

Use injected synthetic providers for ordinary development and database acceptance tests. The fixed `LOCAL-SYNTHETIC-TEST` smoke route is a separate, loopback-only operation; one authorized synthetic OpenRouter request has already been consumed and must not be repeated without renewed approval. A real provider request needs explicit authorization for its specific bounded fictional content. Never place prompts, narratives, transcripts, audio, contacts, OTPs, credentials or access tokens in logs, screenshots or committed artifacts. Diagnostics may use correlation IDs, allowlisted categories, provider status and SQLSTATE only.

Focused tests:

```powershell
.\.venv\Scripts\python.exe -m pytest tests\agents tests\test_identity_ai_contracts.py tests\test_api.py tests\test_providers.py -q -p no:cacheprovider
```

For database workflow verification, use `GRP_DB/scripts/test-fresh-liquibase.ps1` and `GRP_DB/scripts/test-supervisor-routing-upgrade.ps1` against disposable local databases. For independent development, run PostgreSQL/Liquibase in Docker, FastAPI with `./start-api.ps1`, the worker with `./start-worker.ps1`, and Expo with `npm run web` in `GRP_UI`. Do not stop a process unless this task started it and verified its PID.
