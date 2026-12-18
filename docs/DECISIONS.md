# FixZup — GRP_AIENGINE Decisions

## Purpose

This register records the current approved design baseline for GRP_AIENGINE. It explains material choices and their rationale; detailed implementation boundaries and contracts are in `ARCHITECTURE.md`, product behavior is in `REQUIREMENTS.md`, and engineering policy is in root `AGENTS.md`. These are design decisions, not evidence that implementation or verification is complete. Routine implementation details may evolve within these boundaries; material changes require owner approval.

## D-01 — Repository ownership and scope

**Decision:** Maintain three independent repositories. GRP_AIENGINE owns the backend, runtime agents and API contracts; GRP_DB owns database schema, seed data and lifecycle; GRP_UI owns the application interface. Read sibling repositories as needed. No GRP_DB or GRP_UI changes within the current backend redevelopment scope.

**Rationale:** Clear ownership, one authoritative source per concern and less context duplication. No shared-context synchronization, additional repository or deployment work is needed. UI contract integration is separately authorized.

## D-02 — Minimal initial product milestone

**Decision:** Deliver passwordless identity/profile, single text/audio grievance submission, durable registration, AI understanding/geography/department/employee selection, validated assignment and citizen/employee retrieval. Use existing Andhra Pradesh master data and employee jurisdictions. Current seeded department coverage is authoritative; Education and Health require future reference/directory expansion. No mandatory pre-submission classification, location selection or clarification.

**Rationale:** Establish one complete, persistent workflow before broader resolution management. Do not invent missing coverage or hardcode deployment-specific IDs. Later capabilities require approved requirements.

## D-03 — Technology stack and module boundaries

**Decision:** Python 3.12, uv, FastAPI/Uvicorn, Pydantic/Pydantic Settings, asynchronous HTTPX, cryptography, Psycopg 3 with pooling, LangGraph stable compatible 1.x, Pytest and Ruff. Keep `grp_app` with distinct API, auth, DB, schemas, services, providers, storage, agents, tools and runtime modules. Graphify is optional development discovery only.

**Rationale:** Use established framework functionality and typed boundaries without speculative abstraction. No ORM, backend schema migration framework, duplicate AI package, separate agent framework or infrastructure without a concrete requirement. Dependency versions must be resolved, locked and tested against GRP_DB's checkpoint setup and reviewed for security.

## D-04 — Single application runtime

**Decision:** Run one Uvicorn serving process with one lifespan-managed asynchronous AI worker, started by `uv run uvicorn grp_app.main:app --reload`. Initialize shared resources and supervise worker startup/shutdown in the application lifecycle. Keep worker logic separately organized in `runtime/worker.py`.

**Rationale:** One command and less local operational complexity, while asynchronous work keeps the API responsive. Restarting the application also restarts the worker; durable queue and checkpoint recovery mitigate this. Independent scaling is deferred. Use nonblocking I/O and verify graceful shutdown, reload safety and worker health.

## D-05 — Central configuration and secrets

**Decision:** Use typed centralized settings with the minimal environment template in Architecture. One configurable reasoning model, one transcription model, MSG91 credentials, local database URL, application environment, separate challenge-encryption/binding-HMAC/session-HMAC keys and explicit local employee sign-in flag. Defaults live in code; preserve actual local secrets and keep them out of Git.

**Rationale:** Avoid unnecessary environment switches while retaining security. Employee bypass defaults false; runtime provider mocks and automatic model fallback are not permitted. Removing redundant configuration must not remove real-content privacy authorization or any authentication safeguard.

## D-06 — PostgreSQL access and schema ownership

**Decision:** Use direct asynchronous parameterized Psycopg queries, pooled connections and repositories grouped by related tables. The local database is `grp_dev` on port `55435`, using runtime role `grp_app`. GRP_DB exclusively owns Liquibase and native checkpoint initialization. No new schema changes are required for this design.

**Rationale:** Reuse the consolidated schema without an ORM or competing migrations. Business services coordinate short transactions, validation and authorization. Agents access bounded tools, not unrestricted SQL. If the actual schema cannot support a security invariant, report the gap for approval rather than bypassing it.

## D-07 — Passwordless identity and session handling

**Decision:** MSG91 is the single OTP provider. Mobile OTP registration with separate login; citizens use mobile or independently verified email; officials use registered official email; administrator uses authorized registered email. Preserve actual user types/roles and secure challenge evidence, expiry, attempts, rate limits, binding and consumption. Use opaque tokens with digest-backed `auth_sessions` instead of JWT infrastructure.

**Rationale:** Existing consolidated account, challenge and session structures suffice as the intended design. OTP proves contact control, not citizenship or official authority. The common verification flag cannot prove separate email ownership; bound verification evidence is required. Enforce expiry, revocation, secure client session transport and server-side authorization.

## D-08 — Isolated local employee auto-login

**Decision:** Allow direct official-email sign-in only for explicitly approved seeded employee identities when `DEV_EMPLOYEE_AUTO_LOGIN=true` in an isolated loopback/local database environment. Issue a real normal-authorization session with distinct test authentication method and audit; never change verification or create an account. Deny citizens, administrators, unknown accounts and hosted/shared environments. Disable access from existing test sessions when the mode is no longer permitted.

**Rationale:** Owner can test assignments without access to real employee inboxes or phones. This is not official authentication and must never grant additional authority. Default disabled, enforce in code, and test negative cases. Immediate sign-in requires a documented client contract adjustment.

## D-09 — REST APIs and durable submission

**Decision:** Keep `/api/v1` FastAPI REST contracts wherever compatible, thin routers, Pydantic schemas and generated OpenAPI. One grievance submission endpoint for text/audio; persist ticket, initial activity, attachment metadata and AI run before returning the reference. Use idempotency keys and request digests. Read persisted status/results through normal REST requests and polling. No public per-agent endpoints.

**Rationale:** Retain existing frontend integration while removing unnecessary pre-submission processing dependencies. No WebSocket, GraphQL, gRPC or gateway is needed. Generate `contracts/openapi.json`; document breaking UI changes for the separate UI stage. Return actual results and truthful null/pending states, never compatibility stubs that invent success.

## D-10 — Local file storage

**Decision:** Store original audio and evidence files privately in Git-ignored `GRP_AIENGINE/storage/`; use `grp_app/storage/service.py` and `local.py`. Keep relative references and metadata in existing `grp.ticket_attachments`. No binary database column, storage schema change or cloud adapter now.

**Rationale:** Simple local operation with a stable boundary for future cloud migration. Preserve original recordings for retries. Use safe generated keys, upload validation, authorization, atomic publication and orphan handling. Database and filesystem operations are not one atomic transaction; explicitly test failure and replay. Proposed limits are 5-minute audio and 10 MB per file, subject to real provider/content validation.

## D-11 — OpenRouter models and external processing

**Decision:** OpenRouter is the sole AI model provider. Start all four agents with `openai/gpt-6-luna`; use `openai/whisper-large-v3` for transcription inside Intake. Share one async provider layer. Native tool calling, schema-validated outputs and bounded model/tool budgets. Model choice remains configurable; do not introduce automatic fallback.

**Approved correction, 2026-12-18:** Automatic model switching and reasoning-provider fallback remain prohibited. OpenRouter-managed inference-provider routing is permitted for authorized synthetic transcription in local development because its transcription endpoint does not apply per-request provider pinning or fallback controls. Zero-data-retention and denied-data-collection requirements remain in force; actual transcription model provenance must be checked where metadata is available, reported mismatches must be rejected, and real citizen content remains blocked without separate approval.

**Rationale:** Minimize integration and model-configuration complexity and allow measured model evaluation. Actual Telugu accuracy, routing accuracy, endpoint access, pricing/usage and provider compatibility require synthetic tests. Preserve applicable zero-data-retention, no-collection, required-parameter and restricted provider routing. Real citizen content requires applicable consent and separately recorded authorization; permitted synthetic testing is not production approval. Fail safely when privacy or provider compatibility cannot be established.

## D-12 — Independent specialist agents

**Decision:** One Supervisor and three specialists: Grievance Intake, Geography, Routing Assignment. Each has typed invocation, prompts, skills and allowed tools. Intake starts as a simple node; Geography and Routing use bounded autonomous subgraphs. Add separate graph/state/node modules only when justified. No agent card JSON or empty future agents.

**Rationale:** Independent problem-solving responsibilities, testability and modular evolution. Transcription and classification belong to Intake; department and employee discovery belong to Routing. Domain skills guide investigations without embedding fixed issue mappings. Resolution planning and other advanced agents are deferred.

## D-13 — AI-derived routing with deterministic integrity

**Decision:** AI interprets grievances, dynamically classifies them, investigates location variants and discovers suitable departments/employees via authoritative tools. No keyword rules, category routing master, issue-designation matrix, hardcoded employee IDs or fixed fallback ranking. Registered geography can disambiguate; when no incident location exists it may be an explicitly recorded assumption. Conflicting or unresolved evidence is not silently replaced. Deterministic business services validate current eligibility, role, department, geography, availability and authority before committing an assignment.

**Rationale:** Preserve genuine AI-driven selection while ensuring data integrity and real authority. No suitable recipient means truthful pending assignment; never invent missing records. Assignment snapshots, activity and audit are transactional and replay-safe. The database, not the model response, is the source of truth for citizen/employee views.

## D-14 — Dynamic Supervisor and controlled registries

**Decision:** Supervisor owns the main LangGraph decision/delegation/evaluation loop. It can request further investigation within bounded budgets, choose valid next actions and finalize through deterministic services. Specialists communicate through the Supervisor. Maintain small typed Python agent and tool registries with enforced agent-specific capabilities and scoped access.

**Rationale:** Avoid a rigid sequential pipeline and avoid giving models unrestricted SQL or protected write authority. Necessary data dependencies remain deterministic. Keep global state minimal; retain specialist investigation in local state. Use internal Python invocations, not agent servers, HTTP APIs or MCP infrastructure.

## D-15 — Native graph persistence

**Decision:** Use native `AsyncPostgresSaver`, strict deserialization and GRP_DB-initialized checkpoint tables. One thread per AI run (`thread_id=str(run_id)`); reuse it for retry/recovery. Per-invocation subgraph persistence, synchronous durability initially, hierarchical `ai_agent_executions`, separate business and execution state. No long-term cross-ticket memory or custom checkpoint framework.

**Rationale:** Framework-native recovery and observable execution without redundant state stores. Checkpoints do not guarantee exactly-once side effects; protect business operations with idempotency and transactions. Verify resume, replay and dependency compatibility on actual PostgreSQL.

## D-16 — Durable queue, lease and retries

**Decision:** Use `grp.ai_runs` as the queue with atomic row-lock claims, lease owner/token/expiry, renewal, bounded retry/backoff and fenced protected writes. Enforce exclusive checkpoint-thread execution; proposed session-level advisory-lock guard must be tested against stale execution and connection loss. Start with one active run, 2-second polling, 120-second lease, 30-second renewal, 3 attempts, 30/120-second retry delays.

**Rationale:** Recovery without Redis/Celery/Kafka or additional tables. Separate technical failures from valid business unresolved outcomes. Lease expiry alone does not guarantee checkpoint exclusivity. Fail closed if safe fencing cannot be verified. Tune timing after local evidence; no indefinite processing loop.

## D-17 — Verification and observability

**Decision:** Use application logs, existing audit and AI execution tables, generated API contracts, and meaningful unit, integration, recovery and authorization tests. Record concise decision evidence and actual available model usage, not private reasoning, secrets, raw audio or unnecessary PII. Test with synthetic English/Telugu cases and actual local DB references, including negative cases and interrupted processing.

**Rationale:** Demonstrate persisted end-to-end outcomes and diagnose failures without extra observability services. Model quality and provider support are not assumed. Distinguish unit/fake, real local database, permitted live provider and later UI/device verification. Humans own publication, deployment and production security approval.

## Decision maintenance

Update this register only for material approved decisions; retain one authoritative current technical design and use repository history for superseded content. Implementation status, outstanding work and test evidence belong in the development backlog and normal task reporting. Do not interpret these approved decisions as completed implementation, hosted readiness or permission to expand scope.
