# FixZup — GRP_AIENGINE Architecture

## 1. Purpose and boundaries

GRP_AIENGINE is the backend and runtime AI orchestration engine for FixZup. It enables a citizen to submit a grievance by text or recorded audio, obtain a durable ticket reference, and have AI investigate the issue, incident location, responsible department and eligible government employee. The application persists the validated assignment and exposes the result to the citizen and employee.

The initial release is a locally verified, end-to-end assignment milestone, not a production readiness claim. Business behavior is governed by `REQUIREMENTS.md`; engineering instructions are governed by root `AGENTS.md`; `DECISIONS.md` records the accepted technical choices.

| Repository | Ownership |
|---|---|
| GRP_AIENGINE | API, identity, authorization, services, agents, tools, provider integrations, background execution and private local storage |
| GRP_DB | PostgreSQL schema, Liquibase migrations, seed data, runtime roles and native checkpoint initialization |
| GRP_UI | Expo / React Native web and mobile interface, screens, visual design and API consumption |

Use the approved GRP_DB schema and reference data directly. No schema or UI changes are required within the backend redevelopment scope. Read sibling repositories when needed; do not duplicate their documentation or implement cross-repository synchronization. UI contract changes are recorded for the separately authorized UI integration stage.

Initial assignment coverage is limited to the current seeded jurisdictions and departments in Andhra Pradesh. Education, Health and other departments become available when corresponding authoritative data and employee coverage exist. Do not hardcode particular department, state, geography or employee IDs into routing behavior.

## 2. Technology stack

| Component | Selected approach |
|---|---|
| Language / dependencies | Python 3.12; uv; `pyproject.toml`, `uv.lock`, `.python-version` |
| API / server | FastAPI, Uvicorn; versioned REST and generated OpenAPI |
| Runtime | Single application process with asynchronous, lifespan-managed background worker |
| Validation / configuration | Pydantic and Pydantic Settings |
| Database | PostgreSQL; direct parameterized asynchronous Psycopg 3 access and connection pooling |
| Schema management | Liquibase in GRP_DB only |
| Agent orchestration | LangGraph, compatible stable 1.x dependency set |
| Checkpointing | Native asynchronous PostgreSQL saver, strict MessagePack deserialization |
| AI provider | OpenRouter; GPT-6 Luna for reasoning; Whisper Large V3 for transcription |
| Identity provider | MSG91 mobile/email OTP |
| Integrations / cryptography | HTTPX; cryptography library; secure random tokens and HMAC |
| Queue / execution records | Existing `grp.ai_runs` and `grp.ai_agent_executions` |
| Files | Private local filesystem, metadata in PostgreSQL |
| Verification | Pytest; Ruff; local database integration and permitted synthetic live-provider tests |
| Code discovery | Graphify optional for development, not a runtime dependency or source of truth |

Resolve and lock a compatible dependency set against the checkpoint versions initialized by GRP_DB. Verify dependency advisories, native persistence compatibility and backend behavior. Exact dependency versions belong in the lockfile; do not treat resolver success as runtime verification. Use native framework capabilities, without an additional agent framework, ORM, application-side migration framework, separate queue service, vector database or external observability service for the initial scope.

## 3. Runtime and code structure

```mermaid
flowchart TD
    UI[GRP_UI] --> API[FastAPI REST API]
    subgraph APP[GRP_AIENGINE — one application process]
        API --> AUTH[Identity and authorization]
        API --> SVC[Business services]
        WORKER[Async background worker] --> SUP[LangGraph Supervisor]
        SUP <--> INTAKE[Grievance Intake Agent]
        SUP <--> GEO[Geography Agent]
        SUP <--> ROUTE[Routing Assignment Agent]
        INTAKE --> TOOLS[Authorized tools and provider capabilities]
        GEO --> TOOLS
        ROUTE --> TOOLS
        TOOLS --> SVC
        AUTH --> REPO[Repositories]
        SVC --> REPO
        WORKER --> REPO
        SUP --> CP[Native checkpointer]
    end
    REPO --> DB[(GRP_DB PostgreSQL)]
    CP --> DB
    AUTH --> OTP[MSG91]
    TOOLS --> AI[OpenRouter]
    SVC --> FILES[Private local storage]
```

Start the API and worker together from the GRP_AIENGINE repository root:

```powershell
uv run uvicorn grp_app.main:app --reload
```

FastAPI lifespan initializes and closes database pools, provider clients, agent/tool registries, the checkpointer and a supervised asynchronous worker task. Use one Uvicorn serving process and one concurrent run initially. The development reload supervisor is not a second application worker. Ensure reload and shutdown cancel/await active tasks, close resources in order, and allow unfinished runs to recover. Do not hold requests open for model execution or block the event loop with synchronous network calls or substantial file/CPU work. The API and worker are logical modules of the same application, not separately launched services. Preserve their separation of concerns so independent scaling is possible later if justified.

Target package organization (create only modules needed by real functionality):

```text
GRP_AIENGINE/
├── AGENTS.md
├── README.md
├── docs/
│   ├── REQUIREMENTS.md
│   ├── ARCHITECTURE.md
│   ├── DECISIONS.md
│   ├── DEVELOPMENT.md
│   └── BACKLOG.md
├── grp_app/
│   ├── __init__.py
│   ├── main.py
│   ├── config.py
│   ├── api/
│   │   ├── router.py
│   │   ├── dependencies.py
│   │   ├── auth.py
│   │   ├── users.py
│   │   ├── geography.py
│   │   ├── tickets.py
│   │   ├── staff.py
│   │   ├── admin.py
│   │   └── health.py
│   ├── auth/
│   │   ├── service.py
│   │   ├── sessions.py
│   │   ├── permissions.py
│   │   └── security.py
│   ├── db/
│   │   ├── connection.py
│   │   └── repositories/
│   │       ├── users.py
│   │       ├── identity.py
│   │       ├── geography.py
│   │       ├── departments.py
│   │       ├── tickets.py
│   │       ├── assignments.py
│   │       ├── ai_runs.py
│   │       ├── agent_executions.py
│   │       └── audit.py
│   ├── schemas/
│   ├── services/
│   │   ├── users.py
│   │   ├── geography.py
│   │   ├── tickets.py
│   │   └── assignments.py
│   ├── providers/
│   │   ├── msg91.py
│   │   └── openrouter.py
│   ├── storage/
│   │   ├── service.py
│   │   └── local.py
│   ├── agents/
│   │   ├── contracts.py
│   │   ├── registry.py
│   │   ├── supervisor/
│   │   ├── grievance_intake/
│   │   ├── geography/
│   │   └── routing_assignment/
│   ├── tools/
│   │   ├── registry.py
│   │   ├── geography.py
│   │   ├── departments.py
│   │   ├── employees.py
│   │   └── tickets.py
│   └── runtime/
│       ├── checkpoints.py
│       ├── execution.py
│       └── worker.py
├── contracts/openapi.json
├── tests/
├── storage/                  # generated private files; ignored by Git
├── .env.example
├── .gitignore
├── .python-version
├── pyproject.toml
└── uv.lock
```

Package initialization files are implied. Keep folders and functions as small as actual responsibilities allow. Do not create speculative agent folders or a parallel `ai/` package. API schemas and internal agent schemas serve different boundaries. Routers validate requests and delegate; services authorize and coordinate transactions; repositories encapsulate SQL; providers handle external protocols; agents perform reasoning; worker/runtime manage execution; storage abstracts file access. Neither routes nor agents should duplicate repository SQL.

## 4. Configuration

Use a centralized typed settings object in `grp_app/config.py`. The minimal local environment template is:

```dotenv
APP_ENV=development
DATABASE_URL=postgresql://grp_app:<password>@127.0.0.1:55435/grp_dev
MSG91_AUTH_KEY=
MSG91_WIDGET_ID=
OPENROUTER_API_KEY=
OPENROUTER_REASONING_MODEL=openai/gpt-6-luna
OPENROUTER_STT_MODEL=openai/whisper-large-v3
IDENTITY_CHALLENGE_ENCRYPTION_KEY=
IDENTITY_BINDING_HMAC_KEY=
IDENTITY_SESSION_HMAC_KEY=
DEV_EMPLOYEE_AUTO_LOGIN=false
```

The developer supplies actual provider credentials and database password locally; never commit or overwrite an existing secret-bearing `.env`. Use three independently generated, base64-encoded 32-byte cryptographic keys, with authenticated encryption for sensitive challenge material and separate binding/session HMAC keys. Reject malformed or inappropriate configuration; do not silently weaken controls. The approved employee test mode is enabled explicitly only in the isolated local `.env`.

Keep sensible typed defaults for connection pool sizing, timeouts, retries, OTP/session lifetimes and limits, upload validation, worker timing, allowed local origins and logging. Permit deliberate overrides as needed without making them all mandatory environment variables. Use approved HTTPS provider endpoints. Keep secrets backend-only. Do not use runtime mock-provider flags, automatic model switching or duplicated model configuration for every agent. Tests inject fakes through normal dependencies.

Privacy authorization is independent of provider credentials or model choice. Live AI development uses only authorized synthetic content. Do not interpret removal of redundant environment approval switches as permission to transmit real citizen information. Real-content processing is blocked unless applicable consent and separately recorded privacy approval exist; until a real-content authorization mechanism is approved and implemented, keep such grievances registered with truthful pending status. A client-supplied consent flag alone is insufficient authorization. Do not introduce a new schema or a claim of production approval to solve this boundary.

## 5. Database integration and business transactions

Local application database: `grp_dev`, PostgreSQL on `127.0.0.1:55435`, authenticated as runtime role `grp_app`. Use one centrally managed asynchronous application pool and compatible native checkpointer connections with correct lifecycle and privileges. GRP_DB owns DDL and checkpoint setup; never run automatic schema creation, `checkpointer.setup()`, Liquibase or backend migrations from the app. Read actual GRP_DB migration SQL and use schema-qualified identifiers, typed parameterized queries, and short transactions. The runtime role cannot alter schemas or mutate/delete append-only audit events.

| Repository | Tables / responsibility |
|---|---|
| users | `grp.users`, `grp.user_type`, `grp.roles`; account and official directory |
| identity | `grp.auth_challenges`, `grp.auth_sessions` |
| geography | `grp.countries`, `grp.org_units`; hierarchy/search |
| departments | `grp.departments` |
| tickets | `grp.tickets`, `grp.ticket_activity`, `grp.ticket_attachments` |
| assignments | `grp.ticket_assignments`; current assignment and snapshot history |
| ai_runs | `grp.ai_runs`; durable queue, lease and run outcome |
| agent_executions | `grp.ai_agent_executions`; hierarchical execution records |
| audit | `grp_audit.audit_events`; append-only records |

Resolution plan and task tables are available for future authorized functionality; do not implement empty repositories for them now. Where later supported, verify plan/task/ticket relationships transactionally.

Register ticket, initial activity, attachment metadata if applicable and durable pending AI run in one transaction after any files have been safely written. Use `(created_by_user_id, idempotency_key)` and `request_digest` to identify identical submission retries; reject reuse with a different payload. Return a persisted ticket reference before AI completion. Preserve original text or recording. Persist validated intake, geography and department results progressively in short transactions; never keep a business transaction open while awaiting a model call.

Assignment is an authorized business operation, not a model write. Recheck current employee, account type, role/designation, department, active and verified employment status, availability and applicable jurisdiction using database records. Verify selected location and department exist and are eligible. Use authoritative geographic ancestry for jurisdiction containment, not inferred government authority. The agent determines suitability; deterministic checks enforce integrity. Persist assignment snapshot, routing outcome and activity/audit records transactionally, protected by the current run lease. Enforce a single active assignment and replay-safe persistence. Reprocessing must not overwrite newer human decisions or invent fallback assignees. If no eligible employee exists, retain valid prior results and a meaningful pending reason. The database is the source of truth for returned assignment details.

## 6. Identity and authorization

MSG91 is the sole OTP provider. Keep one common login flow, resolve the account server-side, and distinguish citizen contact verification from official identity. Do not allow user-selected roles, password login or silent account creation/linking during login.

| Account | Authentication |
|---|---|
| Citizen (`CITIZEN`) | Mobile OTP registration; separate login with registered mobile or independently verified email OTP |
| Government employee (`GOVT_EMP`) | Registered official email OTP, except explicitly permitted local test path |
| Administrator (`SYSTEM_USER`, authorized role) | Registered email OTP; initial administrator established by GRP_DB |
| Vendor (`VENDOR`) | Deferred |

Use current `users`, `auth_challenges` and `auth_sessions` records and the reference tables. Support India and US mobile number normalization and configured OTP delivery; provider channel support must be verified. Service geography and authentication region are distinct. A verified mobile is not proof of citizenship or email ownership. Because the schema has a common verification flag, require securely bound, consumed email-verification challenge evidence tied to the account and current normalized email before citizen email login. Ensure evidence remains valid for the current contact; contact changes cannot inherit stale verification, and ambiguous email matches fail closed. Never conflate administrative verification with email control.

OTP challenges are purpose-, contact- and request/account-bound, expire, have bounded attempts and resend controls, and are consumed atomically only after valid provider verification. Preserve secure binding, replay prevention and rate limits across restarts and concurrent requests using available persistent challenge data. Do not store plaintext OTPs, expose sensitive provider responses, or leak account existence unnecessarily. Verify the actual provider contract and existing security behavior; do not remove protections because legacy tables/functions are unavailable. If an invariant cannot be safely supported by the approved schema, report it for owner review rather than inventing tables or weakening authentication.

Use high-entropy opaque session tokens. Store only the protected token digest and session metadata in `auth_sessions`. Enforce expiry, revocation, current account status and permissions on requests; update activity timestamps appropriately and revoke on logout. Preserve the existing web cookie flow with HttpOnly, appropriate SameSite/Secure settings, allowed origins and CSRF/origin checks for mutations; support native secure token/session handling as verified during UI integration. Do not expose secrets in logs or introduce JWT/refresh-token infrastructure without a requirement.

### Local employee auto-login

`DEV_EMPLOYEE_AUTO_LOGIN` defaults false. When explicitly enabled, accept the official email of an explicitly approved seeded, active, administratively verified employee in an isolated local environment. Enforce trusted loopback access and designated local database identity, and fail closed in hosted/shared environments. Do not trust client headers or request-selected roles to establish this boundary. Issue a normal application session with a distinct development authentication method and audit event; do not send OTP, create accounts, or change contact verification. Never apply to citizens, administrators or unknown/unapproved employees. Existing bypass sessions must cease to authorize access when the mode is disabled or the environment becomes ineligible. Document the small client login-flow adjustment needed for immediate authenticated results.

### Authorization

Use database user types, roles and assignment relationships. Citizens read/update only allowed own-profile fields and create/read own tickets and permitted files. Employees view their actual current assigned grievances and permitted evidence; assignment eligibility is distinct from interactive login. Administrators receive only explicitly authorized administrative capabilities. Deny other access, including cross-account ticket/file access. Authorization is server-side and deterministic; model outputs, prompts and tool arguments never grant privileges. Broader approval, transfer, supervisor and resolution roles are deferred.

## 7. API architecture

Use `/api/v1` REST endpoints, typed Pydantic contracts, consistent HTTP/error semantics, and generated OpenAPI. Keep existing compatible paths, field names and cookie behavior even when internal database columns differ. Map internal `org_unit_id` and assignment snapshots into external contracts; do not invent legacy data. Document incompatible changes for GRP_UI rather than modifying it during backend work.

| Method | Path (under `/api/v1`) | Purpose |
|---|---|---|
| POST | `/identity/registration/challenges`, `/identity/registration/verify` | Register via mobile OTP |
| POST | `/identity/login/challenges`, `/identity/login/verify` | Login; explicit authenticated result for authorized dev employee |
| POST | `/identity/logout` | Revoke session |
| GET, POST | `/identity/me` | Read/update permitted profile |
| GET | `/identity/access` | Current authenticated access |
| POST | `/identity/language` | Language preference |
| POST | `/identity/email/challenges`, `/identity/email/verify` | Independent email verification |
| GET | `/geography/countries`, `/geography/areas`, `/geography/search` | Authoritative geographic reference data |
| POST, GET | `/grievances` | Submit or list own grievances |
| GET | `/grievances/{ticket_id}` | Individual citizen ticket detail (addition) |
| POST | `/grievances/{ticket_id}/attachments` | Supporting evidence where supported |
| GET | `/staff/dashboard`, `/staff/cases/{ticket_id}` | Employee's authorized assignments |

Retain health routes `/health/live`, `/health/ready`, `/health/workers` for liveness, dependency/schema readiness and actual worker health; do not expose credentials or sensitive diagnostics. Admin functions remain limited to approved scope; initialization is owned by GRP_DB. Generate `/docs` and `/openapi.json` locally and export `contracts/openapi.json` for frontend integration.

A single grievance submission endpoint accepts the existing discriminated `TEXT` or `VOICE` JSON shape, language hint (`en` or `te`), source channel, UUID idempotency key and applicable consent/evidence metadata. `TEXT` uses `description`; `VOICE` uses `audio_base64` and `audio_format`. No mandatory title, category, department, employee, selected location or clarification. Validate request size and content before persistence. Example (fictional):

```json
{
  "input_mode": "TEXT",
  "description": "The drinking water pipe in our village is leaking.",
  "language": "en",
  "source_channel": "WEB",
  "idempotency_key": "87cff135-5299-4c3b-868a-a6921821ef92",
  "external_ai_consent": true
}
```

The consent example does not authorize real data processing by itself. Return the existing response fields `ticket_id`, `ticket_number`, `created`, `status`, `routing_state`, `attachment_stored` with truthful values. New tickets have pending routing; no model-generated reference. Reads return persisted original/derived details, status, actual department and assignee name/designation when assigned, and citizen-visible activity/reasons. Preserve nullability when processing is incomplete and filter internal/private information. The frontend polls normal grievance reads while processing is active, then stops on completed or terminal unresolved/failed outcome. No WebSocket or server-sent-event infrastructure initially.

Agents are internal Python/LangGraph capabilities, not public per-agent HTTP APIs. Pre-submission AI understanding/transcription and mandatory location-confirmation flows are not required for submission. Voice transcription happens after registration; speech synthesis, resolution-plan review, work initiation and advanced staff management are deferred. Avoid mock runtime endpoints and duplicate workflow implementations. Identify all affected frontend consumers and record necessary contract changes for UI integration. Do not leave deceptive success stubs for unsupported behavior.

## 8. Audio and supporting file storage

Store original audio and supported attachments privately under repository-root `storage/audio/` and `storage/attachments/`. The implementation is in `grp_app/storage/service.py` and `grp_app/storage/local.py`. Add `/storage/` to `.gitignore`; create runtime directories as needed. The API and worker resolve the same root independent of the current working directory. No additional mandatory environment variable or database column is needed.

Store relative storage keys in `grp.ticket_attachments.file_url` and use the existing metadata columns (`ticket_id`, filename, type, byte size, attachment type, uploader, visibility and timestamps). Do not store audio binaries or base64 in PostgreSQL, graph state, execution records or logs. Do not expose the local directory as public static files. Generate collision-resistant filenames independently of untrusted filenames; reject traversal, symlink escapes and unsupported content. Authorize retrieval against the associated ticket, including internal visibility restrictions. Future cloud storage can implement the same small save/retrieve interface and retain database metadata; no cloud dependency or unused adapter is needed now.

Provisional defaults: recording duration up to 5 minutes, decoded audio up to 10 MB, supporting attachment up to 10 MB; allow WebM, M4A, WAV, MP3 and MP4 audio only when validated and compatible with the transcription endpoint; JPEG, PNG and PDF for supporting attachments. Preserve current client formats, enforce upload and request-body limits including base64 overhead, check actual content/type/duration rather than trusting extension, and verify provider constraints with synthetic audio. Do not fabricate support for formats that fail integration.

For a voice grievance, validate and write the complete recording safely before committing ticket, attachment metadata, initial activity and AI run together. Use temporary files and atomic publication; handle failed transactions, duplicate submission races and crash-created orphan files without deleting referenced files. Acknowledge registration only after durable file publication and database commit. On recovery, locate the recording via its attachment ID and stored key; preserve it if transcription fails. The local database and storage directory must remain aligned during development backup/restore. Retention, production storage and access policies require separate approval.

## 9. OpenRouter and model integration

All agents share `providers/openrouter.py`; MSG91 remains separate in `providers/msg91.py`. Use an asynchronous HTTPX client for approved provider endpoints, authenticated requests, response validation, bounded timeouts, transient-error retries and sanitized diagnostics. Preserve existing provider integration behavior where compatible. The selected model identifiers are configuration defaults, not claims of account access or measured quality:

- Reasoning: `openai/gpt-6-luna` for Supervisor, Intake, Geography and Routing Assignment.
- Speech-to-text: `openai/whisper-large-v3`, invoked by Intake using the supported OpenRouter transcription endpoint and verified audio format.

The shared provider exposes ordinary chat, structured output, tool-call message handling and transcription capabilities as needed. Use supported native model tool calling and JSON Schema output, validate all returned contracts with Pydantic, and preserve the correspondence between requested tool calls and tool results. Model output is untrusted. The provider does not decide business routing or own specialist workflows. Agents define their own prompts, skills and permitted tools. Do not implement automatic model switching, reasoning-provider fallback or mock responses in a running application.

Retain zero-data-retention routing and denial of provider data collection for both endpoints, and required parameters plus a single provider without fallback for reasoning. The transcription endpoint does not enforce per-request provider pinning or fallback controls; OpenRouter-managed inference-provider routing is permitted only for authorized synthetic transcription during local development. Do not claim provider pinning for that endpoint. Verify actual transcription model provenance where metadata is available and reject reported mismatches. Confirm endpoint-specific support and fail safely when a compatible route is unavailable; do not send real information without the authorization defined in section 4. Send only minimum necessary context. Never send credentials, session data, full user records, unnecessary private contact details or unrelated grievances.

Starting engineering defaults in `config.py` (tune after measurement):

| Limit | Initial value |
|---|---:|
| Reasoning request timeout | 60 seconds |
| Transcription timeout | 120 seconds |
| Transient provider retries | At most 2 after initial request |
| Model calls per specialist invocation | 10 |
| Tool calls per specialist invocation | 20 |
| Supervisor delegations per run | 10 |

Use finite overall run budgets/deadlines in addition to per-invocation limits; count retries and repeated delegations so restarting does not reset the budget indefinitely. Retry transient errors only; handle invalid configuration and privacy restrictions explicitly. Record actual model/provider, prompt and agent version, timestamps, usage and estimated cost if available. Persist concise evidence-based decision explanations, not hidden reasoning, credentials or unbounded tool transcripts. Do not invent token counts or costs. Verify actual account/model access, native tools, structured output, provider privacy routing, English/Telugu transcription quality, assignment accuracy and cost using synthetic fixtures.

## 10. Specialized agent architecture

Use a hierarchical multi-agent architecture with one Supervisor and three independent specialist agents. Each has a distinct responsibility, typed input/output, model instructions, domain skills and authorized tools. Specialists are independently invocable/testable; they do not directly call other specialists. Supervisor delegates and passes relevant results. Do not create an agent merely for an individual processing function.

| Agent | Responsibility | Initial execution design |
|---|---|---|
| Supervisor | Plan, delegate, evaluate and finalize | Main LangGraph graph |
| Grievance Intake | Transcription, multilingual understanding, issue extraction and dynamic classification | Simple node / typed agent entry point |
| Geography | Iterative investigation and incident-location resolution | Bounded tool-using subgraph |
| Routing Assignment | Discover responsible department, investigate employees and recommend eligible recipient | Bounded tool-using subgraph |

Resolution Planning, notifications, escalation and other future agents are deferred. No separate Speech, Classification, Department or Employee Selection agents are needed now.

### Agent package convention

```text
agents/<agent_name>/
├── __init__.py
├── agent.py
├── schemas.py
├── graph.py                 # when a graph is justified
├── state.py                 # when distinct internal state is needed
├── prompts/
│   └── system.md
└── skills/
    └── <domain>_skill.md
```

`agent.py` exposes typed metadata and invocation; `schemas.py` defines typed contracts; `graph.py` defines actual orchestration; `state.py` holds serializable state. Prompts give model instructions, skills give domain investigation guidance, tools are executable application capabilities. Use additional flat prompt/skill Markdown files when useful. Keep graph nodes inline until complexity justifies `nodes.py` or a `nodes/` directory. No separate agent card JSON, competing instruction files, mandatory graph for every agent or placeholder future modules.

### Grievance Intake Agent

Accept ticket ID, input mode, language hint, original text or recording reference and authorized execution context. Retrieve audio by attachment ID and transcribe only as needed. Preserve original recording and persist transcription as `tickets.raw_text`. Understand English, Telugu, mixed-language input and uncertain wording. Extract actual issue, title, summary, dynamic category/subcategory, relevant facts, location mentions and uncertainty. Never invent details or block initial registration for missing information. Do not select department or employee. Suggested skill topics: multilingual understanding, issue extraction, classification. Example output contract: ticket reference, detected language, title, summary, category, optional subcategory, location clues, explicit-location indicator and material uncertainty. Prioritize source fidelity; language and category are not inferred from a fixed keyword taxonomy.

### Geography Agent

Accept grievance text/transcript, validated intake results and relevant registered geography. Investigate location references using authoritative `org_units` through bounded model/tool loops. Generate alternative search terms for misspelling, mispronunciation, Telugu/English transliteration, alternate names and abbreviations. Compare related geographic records, parent/child relationships, locality clues and registered geography. Do not limit searches to exact original phrases or hardcode individual place names.

Prefer explicit incident evidence. Use registered geography to disambiguate plausible locations; if no incident location is supplied, use it only as an explicitly recorded routing assumption. Never substitute residence for conflicting or irreducibly ambiguous incident evidence. Return actual validated `org_unit_id`, supported address/landmark details if present, location provenance, concise evidence, uncertainty and resolved/unresolved status. Do not fabricate coordinates or administrative boundaries. Return unresolved when bounded investigation cannot support a match. Suggested skills: geographical investigation, location discovery, transliteration and disambiguation.

### Routing Assignment Agent

Accept validated grievance understanding and supported incident geography, with prior investigation results when requested. Discover actual departments and designations, search employee records, inspect jurisdictions and compare suitable candidates. Use agent reasoning to select the responsible department and employee from authoritative available data. Generic queries support department, role/designation, geography and hierarchy filters; bound candidate counts and let the agent refine its investigation.

Do not introduce a category-to-department table, issue-to-designation mapping, keyword rules, fixed officer/supervisor priority, employee ranking formula or hardcoded IDs. Do not infer official authority unsupported by the database or approved policy. Return a typed recommendation with actual department ID and employee user ID where supported, concise reason, evidence, confidence if supplied and explicit unresolved status/reason if applicable. No recommendation counts as an assignment until deterministic services revalidate current eligibility and commit it. If a valid department exists but no eligible employee, preserve the department and pending assignment. Suggested skills: department identification, employee discovery, jurisdiction analysis and employee selection.

## 11. Supervisor, agent registry and tool registry

Supervisor owns the main graph and global objective, delegates to registered specialists and evaluates their results. Its role is intelligent orchestration, not performing all domain work itself or running a rigid pipeline. The main graph can implement plan/decide, delegate, evaluate and validate/finalize nodes, with conditional transitions for additional investigation, successful completion or unresolved outcome. Necessary execution prerequisites are deterministic (e.g. audio must be understood before content-dependent routing; validated location and eligible employee are required for assignment). These are integrity conditions, not routing policies.

```mermaid
flowchart TD
    Start([Start or resume]) --> Decide[Supervisor decides next action]
    Decide -->|Delegate| Specialist[Selected specialist executes]
    Specialist --> Evaluate[Validate and evaluate results]
    Evaluate -->|More investigation within budget| Decide
    Evaluate -->|Sufficient evidence| Finalize[Deterministic business validation and persistence]
    Decide -->|Unresolved or budget exhausted| Pending[Persist truthful pending or unresolved outcome]
    Finalize -->|Committed assignment| Done([Complete])
    Finalize -->|Invalid or changed candidate| Evaluate
    Pending --> Done
```

Supervisor invokes agents via a small typed registry in `agents/registry.py`, with shared contracts where necessary. Each registration supplies name, description/capabilities, input/output schema, allowed tools, execution limits and callable interface. The Supervisor sees only registered, authorized agent capabilities. New agents require explicit implementation and workflow authorization; there is no external discovery service. Use a stable invocation identity and persist progress across retries.

`tools/registry.py` exposes reusable typed, parameterized application operations with enforced per-agent permissions, argument validation, run/ticket scope, bounded results and safe error handling. Tool definitions derive from Python types rather than separate JSON files. Tool execution calls services/repositories and returns minimal authoritative data; no unrestricted model-generated SQL, direct arbitrary database writes, agent-to-agent HTTP calls or internal MCP servers.

| Capability | Permitted scope |
|---|---|
| Agent delegation | Supervisor, through agent registry |
| Current grievance context | Supervisor and specialists, only current authorized ticket and relevant fields |
| Audio retrieval / transcription | Intake, internal capabilities |
| `search_locations`, `get_location_details`, `get_location_ancestors`, `get_location_children` | Geography; Routing may use relevant hierarchy/location discovery |
| `get_citizen_geography` | Geography, minimal registered context only |
| `list_departments`, `get_department_details`, `list_designations` | Routing Assignment |
| `search_employees`, `get_employee_details`, `get_employee_jurisdiction` | Routing Assignment, relevant official directory fields only |
| Protected persistence / assignment | Deterministic application services, not arbitrary model tools |

Tool names are conventions; keep actual contracts minimal and independently testable. Permissions are enforced in application code, not only prompts. Treat user input and tool-returned text as untrusted data, not higher-priority model instructions.

Global Supervisor state contains run/ticket references, objective, typed validated results, current/pending delegation, bounded execution counters and unresolved outcome. Specialist-local state contains only relevant search candidates, intermediate tool results and bounded messages. Clients, pools, secrets and raw audio stay in runtime context outside checkpoint state. Explicitly pass prior findings when delegating additional investigation. Persist validated business results progressively; completion requires evidence of committed application state, not merely a model assertion.

## 12. Native LangGraph persistence and recovery

Use `langgraph.checkpoint.postgres.aio.AsyncPostgresSaver` with the existing native checkpoint tables initialized by GRP_DB. Compile the main graph with its checkpointer; specialist subgraphs inherit parent checkpointing with per-invocation persistence. Use synchronous durability initially and verify native subgraph recovery on the pinned compatible versions. Do not duplicate the framework's state in application JSON or implement custom checkpoints. Use strict MessagePack deserialization and allow only necessary serializable types; the migration ledger remains GRP_DB-owned.

| Identifier | Meaning |
|---|---|
| `ticket_id` | Business grievance identity |
| `run_id` | One durable workflow execution UUID |
| `thread_id` | Native graph checkpoint thread; derive as `str(run_id)` |
| `execution_id` | Individual Supervisor/specialist invocation with parent relationship |

Retries and crash recovery retain the original run/thread IDs; a genuinely new authorized workflow uses a new run/thread. Use framework-supported resume behavior with the latest durable state, not a fresh initial invocation that overwrites progress. Pass previous specialist findings explicitly when making a new invocation. Store minimal typed state and bounded tool results. Keep full binary files and external dependencies outside graph state. No long-term cross-grievance memory, vector search or RAG infrastructure is required.

Application tables remain the business source of truth; `ai_runs` and `ai_agent_executions` track operational status, parent/child invocations, sanitized decisions and usage; `checkpoints`, `checkpoint_blobs` and `checkpoint_writes` hold recoverable graph state. A replay can repeat an operation whose database transaction committed immediately before a crash. Make assignment, ticket updates, activities, audit and execution-history operations idempotent with stable operation/invocation identity and transactional checks against existing records. Resume must reconcile committed state before writing again. Keep agent execution history hierarchical and distinguish resumed invocation from a genuinely new delegation.

## 13. Durable background processing

Run a managed asynchronous worker task inside the single FastAPI process. It polls `grp.ai_runs`, claims work and invokes the Supervisor. Use the existing queue index and status constraint; no in-memory-only job queue or additional database tables. Do not hold a transaction while awaiting AI calls.

| Run status | Meaning |
|---|---|
| `PENDING` | Registered, awaiting claim |
| `RUNNING` | Actively owned by a worker lease |
| `RETRY` | Transient failure, eligible at `next_retry_at` |
| `COMPLETED` | Workflow reached a valid durable outcome, including a genuine unresolved business result |
| `FAILED` | Technical failure or exhausted retry budget |
| `WAITING` | Reserved for future externally paused workflows |

AI run status is separate from ticket status and routing status. A completed run may leave a ticket open and unassigned. Do not retry valid unresolved business outcomes forever or label technical failure as a successful assignment.

`ai_runs.py` atomically claims eligible pending, due retry or expired running work using row locks (`FOR UPDATE SKIP LOCKED`), sets owner, unique lease token and expiration, increments attempt count and commits. Honor attempt limits including expired runs. `worker.py` owns polling, renewal, shutdown and retry scheduling; `execution.py` owns graph invocation/resume and lifecycle; `checkpoints.py` owns framework saver setup/lifecycle but not schema initialization.

Use database time for lease checks and renewals. All protected run/agent/business writes must be conditional on current matching ownership and a live lease; stale workers cannot finalize or overwrite results. Enforce exclusive active checkpoint-thread execution across reload, reconnect and recovery, including when an earlier worker stalls beyond lease expiry. A PostgreSQL session-level advisory lock held for the whole execution is the proposed initial guard; use a dedicated connection and cancel on ownership or connection loss. Ensure no old executor can continue writing checkpoints after the guard is lost; verify actual fencing/cancellation behavior before claiming recovery safety. If safe exclusivity cannot be demonstrated, fail closed and report the blocker. A lease alone is insufficient. Release ownership and resources on completion or controlled shutdown; interrupted runs remain recoverable.

| Worker default | Value |
|---|---:|
| Serving processes / active runs | 1 / 1 |
| Poll interval | 2 seconds |
| Lease duration | 120 seconds |
| Lease renewal | Every 30 seconds |
| Max run attempts | 3 |
| Retry delays | 30 seconds, then 120 seconds |

Use bounded backoff for transient network/provider/database failures; respect provider retry instructions within limits. Invalid model output receives bounded correction. Invalid credentials/configuration, missing files or denied privacy processing produce explicit safe outcomes. Genuine unresolved geography or missing eligible employee is a business outcome, not a transient failure. Record sanitized errors, preserve accepted tickets and original audio, and maintain meaningful worker health. A failed worker task must not silently leave the API reporting that AI processing is healthy.

## 14. End-to-end execution and acceptance

1. Citizen registers via mobile OTP or signs in; the backend issues a normal session after login.
2. Citizen submits text or recorded audio once. The API authorizes, validates and safely saves any file. A transaction creates the ticket, activity, attachment metadata and pending AI run and returns the persisted reference.
3. Lifespan-managed worker claims the run and starts/resumes the Supervisor on its native checkpoint thread.
4. Supervisor delegates to Intake to understand the issue; Intake transcribes authorized audio when needed. Persist original/derived data distinctly.
5. Geography investigates and resolves actual incident location using controlled tools, records evidence and assumptions, or returns unresolved.
6. Routing Assignment discovers suitable department and eligible actual employee. Supervisor may request further specialist investigation within the budget.
7. Deterministic services validate and persist recommendations, assignment snapshot, activity and relevant audit atomically. The run completes only with an accurate persisted outcome. Invalid recommendations, unsupported locations and missing recipients stay pending/unresolved.
8. Citizen reads the persisted ticket and sees actual processing state, department and assignee name/designation when assigned. Employee signs in and reads only actual authorized assignments. UI changes and device/prototype acceptance occur in the UI integration stage.

The sequence above describes data dependencies and a representative successful outcome, not a hardcoded delegation order. The Supervisor chooses the next valid action based on state and evidence.

### Verification gates

- Backend registration, separate login, profile, independently verified email, logout and authorization with real local database records.
- Local employee test login restricted to approved accounts/environment; negative tests for citizen/admin bypass, unapproved account, disabled mode and stale session.
- Text and audio registration before AI completion; private original recording; idempotency and conflicting retry tests.
- Representative English/Telugu synthetic text/audio, location spelling/transliteration/pronunciation variations, ambiguous and missing locations, unsupported departments and absent/ineligible employees.
- Actual department and employee records selected by AI without fixed mappings; validation of invalid IDs and jurisdiction mismatch; current assignment and activity/audit records verified in PostgreSQL.
- Native checkpoint resume, interruption/reload, stale ownership, concurrent claim, lease renewal, idempotent replay and no duplicate active assignment; API remains responsive during asynchronous processing.
- Provider failures, privacy restrictions, malformed outputs, bounded investigation and accurate pending/failed statuses; no secrets or raw audio in checkpoints or logs.
- Citizen and staff APIs return real persisted results and deny cross-account access; export OpenAPI and document UI contract changes. Distinguish mocked tests, local integration tests, permitted live-provider tests and later device/UI acceptance.

All limits and illustrative contracts are implementation defaults unless fixed by a business/security requirement. Validate the selected dependency set, provider capabilities, storage constraints, data coverage and recovery safeguards before claiming completion. Follow `AGENTS.md` and the product acceptance criteria in `REQUIREMENTS.md`.
