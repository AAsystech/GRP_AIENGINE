# FixZup — GRP_AIENGINE Development Backlog

## 1. Purpose

This is the single prioritized backlog for GRP_AIENGINE. It defines the work needed to deliver the initial persistent grievance-assignment workflow and records future product capabilities. It is not a replacement for `REQUIREMENTS.md`, `ARCHITECTURE.md`, `DECISIONS.md`, `DEVELOPMENT.md` or the engineering instructions in `../AGENTS.md`.

The initial milestone is complete when an authenticated citizen can submit text or audio, AI can understand the issue and select an appropriate actual government employee, the backend validates and persists the assignment, and citizen and employee APIs return the persisted outcome. Unresolved cases remain registered and truthful. Actual web/mobile UI acceptance is a separate authorized GRP_UI activity.

Implement the approved minimum complete workflow before expanding functionality. Use existing working code where appropriate; inspect and verify it before deciding what needs replacement. Work item status describes verification against the approved target, not whether some related code already exists.


## Owner-approved Stage 2 amendment

The owner accepts the existing live MSG91 send/verify evidence plus automated identity integration; the combined live registration and separate-login flow was not executed. No further OTP check is required for acceptance. The previously reported local database credential exposure is acknowledged and owner-managed; rotation is not an implementation blocker and has not been claimed. Ordinary citizen grievance text and audio may be processed by OpenRouter with persisted submission consent and required privacy controls. Synthetic inputs remain the development verification practice. Architecture, cleanup and regression verification remain open.

## 2. Priorities and status

| Priority | Meaning |
|---|---|
| P0 | Required to complete the initial backend milestone. |
| P1 | Recommended next capabilities after initial acceptance; requires separate authorization. |
| P2 | Later expansion; requires refined requirements and prioritization. |

Use `Pending`, `In progress`, `Blocked`, or `Verified` for authorized implementation items. Mark an item `Verified` only when its applicable acceptance checks have actually passed. If live credentials, provider access, local infrastructure or an owner decision prevents verification, identify the blocker and the unverified behavior. Do not present a fake-provider result as live-provider success.

The P0 items below start as **Pending verification** against the approved architecture. The ordering is a practical dependency order; related items may be implemented and tested together. The owner authorizes the scope, not an automatically expanding queue. Do not start deferred items without approval.

## 3. P0 — Initial backend milestone

| ID | Work item | Depends on | Requirements | Status |
|---|---|---|---|---|
| B-01 | Backend foundation and configuration | — | R-10–R-12 | In progress |
| B-02 | Consolidated database access and transactions | B-01 | R-01–R-12 | Verified |
| B-03 | Passwordless identity, profiles and sessions | B-02 | R-01, R-02, R-11 | Verified |
| B-04 | Local employee sign-in and authorization | B-03 | R-02, R-09, R-11 | Verified |
| B-05 | Private file storage and durable grievance submission | B-02, B-03 | R-03, R-04, R-10, R-11 | Verified |
| B-06 | OpenRouter provider integration | B-01 | R-05–R-07, R-11, R-12 | In progress |
| B-07 | Agent contracts, registries and controlled tools | B-02, B-06 | R-05–R-07, R-11 | Verified for tested cases |
| B-08 | Grievance Intake Agent | B-05–B-07 | R-05, R-12 | Verified for tested cases |
| B-09 | Geography Agent | B-07, B-08 | R-06, R-12 | Verified for tested cases |
| B-10 | Routing Assignment Agent and validated persistence | B-07–B-09 | R-07, R-10, R-11 | Verified for tested cases |
| B-11 | Supervisor, native checkpoints and execution history | B-07–B-10 | R-05–R-07, R-10 | Verified for tested cases |
| B-12 | Integrated asynchronous worker and recovery | B-05, B-11 | R-04, R-10, R-12 | Verified |
| B-13 | Citizen tracking, employee reads and API contracts | B-04, B-05, B-10 | R-08, R-09, R-11 | Verified |
| B-14 | End-to-end backend verification and review | B-01–B-13 | R-01–R-12; AC-01–AC-11 | In progress |

Current backend evidence: the serving application uses the async Psycopg pool, consent-bound OpenRouter processing, private storage, scoped tools, the Supervisor and three specialists, native PostgreSQL checkpoints and an integrated worker. Model recommendations are validated before persistence. A valid grievance remains registered when processing cannot complete. Synthetic development verification and remaining limits are recorded below.

### B-01 — Backend foundation and configuration
Implement the approved Python 3.12 / uv modular backend structure, compatible locked dependencies, centralized typed configuration and FastAPI lifespan. Replace obsolete runtime components only after reviewing their behavior and consumers. Preserve local secrets and existing human changes. Keep repository guidance concise and authoritative; retain generated contracts and tests where needed.

Acceptance:
- `uv sync --locked` succeeds; the selected LangGraph and native checkpoint packages are compatible with GRP_DB's installed checkpoint schema and strict deserialization. Review current applicable dependency advisories.
- The application uses the approved settings, existing environment credentials and documented local startup command. No credentials are tracked or logged; employee test sign-in defaults to disabled.
- No redundant runtime or mock workflow, unsupported ORM/migration dependencies or conflicting instructions remain in active use. Do not remove valid tests or required behavior to achieve cleanup.

### B-02 — Consolidated database access and transactions
Implement asynchronous Psycopg connections and repositories using actual GRP_DB SQL, reference data and privileges. Replace legacy schema and function calls with approved services and repositories. Keep SQL parameterized, schema-qualified and transactionally scoped. Provide authoritative hierarchy, department, designation and employee lookups.

Acceptance:
- Runtime uses the local `grp_dev` database and `grp_app` role; no backend DDL, automatic checkpoint setup, hosted database access or sibling repository modifications.
- Real PostgreSQL integration tests verify repository reads/writes, rollback, hierarchy and employee eligibility data, and append-only audit behavior.
- No legacy schema dependencies remain in the supported initial runtime; database readiness is truthful.

### B-03 — Passwordless identity, profiles and sessions
Reuse and adapt the MSG91 integration for mobile registration, separate login, email verification, permitted profile changes, language preference and logout. Use the existing account, challenge and session tables. Official authentication uses authorized email, not a personal mobile number alone. Preserve authorized administrator identity and access.

Acceptance:
- India/US mobile input handling, registration without automatic login, separate login and profile operations work against local records.
- Email is independently verified and securely bound to the current account/contact before email login; ambiguous identities fail closed. No implicit account creation or role linking during login.
- OTP expiry, binding, attempt/resend limits, replay prevention, opaque token digest storage, session expiry/revocation and unauthorized access tests pass. Verify actual permitted MSG91 operations separately from injected provider tests.

### B-04 — Local employee sign-in and authorization
Implement the approved isolated development-only direct official email sign-in for the explicitly approved seeded employee directory. Use normal authenticated sessions and server-side access checks; retain separate normal official email OTP authentication. Scope administrative access to approved functions.

Acceptance:
- An approved eligible seeded employee can sign in with the flag explicitly enabled in the isolated loopback environment, using the existing user ID without OTP, verification mutations or elevated rights; audit the test authentication method.
- Disabled mode, unauthorized environment, unknown/unapproved account, citizen/admin bypass and stale development sessions are denied. Disabling the feature invalidates its sessions for access.
- Citizen, employee and admin permissions are independently enforced; ticket and file access is checked against actual ownership/assignment and visibility.

### B-05 — Private file storage and durable grievance submission
Implement the local storage service and single text/voice grievance submission API. Use the Git-ignored repository-root `storage/` directory, generated file names and existing attachment references. Validate content, size and storage path. Keep original files available for retries. Create ticket, initial activity, attachment metadata and pending run transactionally after safe file storage.

Acceptance:
- A valid text or audio submission returns a persisted unique reference before any AI response; no required manual routing fields or clarification.
- Original audio and metadata are retrievable only through authorized operations. Invalid file, oversized request, traversal and failed-registration cleanup tests pass; interrupted file writes/orphans have a safe handling path.
- Identical retries return the same ticket, conflicting reuse is rejected and distinct valid submissions create distinct tickets. Concurrent retries do not duplicate accepted records.
- Lack of external processing authorization or provider availability does not prevent valid durable registration.

### B-06 — OpenRouter provider integration
Use one asynchronous shared OpenRouter client, GPT-6 Luna for reasoning and Whisper Large V3 for audio transcription. Validate structured outputs and native tool requests; preserve approved provider privacy restrictions, timeouts, retry bounds and sanitized diagnostics. No automatic model fallback or runtime fake provider.

Acceptance:
- Provider interface tests exercise structured responses, tool requests, malformed results, transcription, timeout, rate limit and privacy-denied cases.
- With authorized synthetic inputs and available credentials, verify actual model IDs, supported tool/structured output behavior, compatible privacy-restricted routes and audio formats. Citizen consent must be persisted and checked against the owner-approved privacy boundary before processing.
- No secrets, unnecessary personal data or raw audio in logs; process ordinary citizen content only with persisted consent and required provider privacy controls.

### B-07 — Agent contracts, registries and controlled tools
Implement typed invocation/result contracts, Python agent registry and shared tool registry. Provide only needed tools for current agents, backed by shared services and repositories. Keep specialist prompts, skills and state within their own packages.

Acceptance:
- Agents can be invoked independently and discover only their permitted capabilities; the registry enforces tool permissions, argument validation, execution scope and bounded results.
- Location, hierarchy, department, designation, employee and jurisdiction tools return actual database records, not invented values. No arbitrary SQL, unrestricted reads or model-authorized protected writes.
- Tests reject unauthorized tools, invalid arguments and unrelated citizen data access.

### B-08 — Grievance Intake Agent
Implement multilingual grievance understanding and transcription within the Intake Agent. Produce typed original/derived results, meaningful title/summary, dynamic category and relevant location clues without assigning a department or employee.

Acceptance:
- Synthetic English and Telugu text and permitted audio produce useful supported results; original submission/transcript remains distinct from AI-derived summary.
- No hardcoded category master, keyword classification, invented facts or mandatory clarification. Invalid and uncertain outputs are handled truthfully.
- Validated intake results persist safely; transcription failure retains the original recording and ticket.

### B-09 — Geography Agent
Implement autonomous bounded geographical investigation using the actual hierarchy, search tools, alternate spellings, transliteration and registered geography context. Record provenance and material uncertainty.

Acceptance:
- Representative synthetic inputs exercise misspelling, pronunciation/transcription variants, transliteration, duplicate names, parent-child relationships and missing incident location.
- Supported matches return real geographic IDs; missing location may use an explicitly recorded registered-address assumption. Conflicting or irreducibly ambiguous locations remain unresolved rather than being silently replaced.
- No hardcoded location list or single exact-string lookup requirement; bounded tool use and deterministic ID validation are tested.

### B-10 — Routing Assignment Agent and validated persistence
Implement autonomous department and employee discovery using actual reference data, designations and jurisdictions. Validate recommendations in deterministic business services; persist real assignment snapshots, current routing outcome and applicable activity/audit in protected transactions.

Acceptance:
- Representative supported grievances result in an appropriate existing department and employee selected through AI tool use, without predefined mapping or ranking rules.
- Reject fabricated IDs, inactive/unavailable/ineligible employees, wrong department or jurisdiction, stale ownership and conflicting assignments.
- No eligible recipient or unsupported department produces an honest pending/unresolved outcome. Persisted valid recommendations and rationale remain distinct from completed assignment. Replay cannot create duplicate current assignments or overwrite newer authorized decisions.

### B-11 — Supervisor, native checkpoints and execution history
Implement the main LangGraph decision/delegation/evaluation loop, with independent specialist invocations and per-invocation specialist persistence. Use native PostgreSQL checkpoints, one thread per run and hierarchical execution records. Keep runtime dependencies outside state and enforce bounded execution.

Acceptance:
- Supervisor can choose valid specialists, request further investigation, evaluate typed results and finalize only an actually persisted outcome; no rigid agent sequence or unlimited loops.
- Existing checkpoint tables are used without runtime schema setup; checkpoint state is minimal and serializable, with strict deserialization and no raw audio/secrets.
- Real PostgreSQL tests demonstrate checkpoint recovery, hierarchical execution observations, bounded delegation and idempotent replay. Provider traces and decision summaries are appropriately sanitized.

### B-12 — Integrated asynchronous worker and recovery
Start and stop the asynchronous worker through FastAPI lifespan. Use `grp.ai_runs` as the durable queue, atomic claims, lease renewal, stale-owner fencing, exclusive checkpoint-thread execution and bounded retries. Preserve ticket and processing state through restart. Keep worker and API responsibilities distinct within one serving process.

Acceptance:
- The documented single backend command starts API and worker; API remains responsive during AI processing. Worker health reflects actual task state.
- Test concurrent claim, lease renewal/expiry, interrupted execution, retry scheduling, attempt exhaustion and exclusive checkpoint execution including old-worker connection loss. Demonstrate that stale execution cannot write checkpoints or protected business data; fail closed if this cannot be demonstrated.
- Transient failures retry within bounds; unresolved business outcomes are not retried indefinitely. No lost accepted ticket, duplicate active assignment or fabricated success after recovery.

### B-13 — Citizen tracking, employee reads and API contracts
Expose persisted ticket list/detail, assignment name/designation, meaningful processing status, appropriate citizen-visible activities and authorized employee dashboard/detail. Preserve compatible existing API fields; identify incompatible frontend contracts. Export the generated OpenAPI specification.

Acceptance:
- Citizen reads only their own tickets and sees actual persisted assignment data; pending/failed states and nullable derived fields remain truthful.
- Authorized employees retrieve their own actual assignments, including accounts that received a ticket before their first login. Unrelated access and private/internal field leakage are denied.
- OpenAPI matches the running implementation. Record UI integration changes for direct employee login, status polling, recording/submission and retired/deferred endpoints; no GRP_UI changes in this backend scope.

### B-14 — End-to-end backend verification and review
Execute the applicable verification commands and smoke tests in `DEVELOPMENT.md` and acceptance gates in `REQUIREMENTS.md` and `ARCHITECTURE.md`. Test a successful supported text grievance and audio grievance and representative unsuccessful outcomes, using authorized synthetic inputs and actual local database records. Verify assignment from citizen and employee API perspectives.

Acceptance:
- Ruff checks, applicable unit tests, real database integration and security/recovery tests pass. Actual model/provider tests are identified separately with their evidence and limitations.
- Confirm ticket, attachment reference if applicable, assignment, activity, AI run, agent executions and applicable audit records in PostgreSQL. Verify the actual local recording and safe processing on restart.
- All AC-01–AC-11 have evidence or an explicitly reported blocker. Do not treat future UI/device validation as completed backend verification or claim production readiness.
- Provide the human review report required by `../AGENTS.md`. Leave authorized implementation changes unstaged/uncommitted; no publication, deployment or sibling changes.

Current acceptance evidence (synthetic backend fixtures only):

| Criterion | Status | Evidence and remaining limit |
|---|---|---|
| AC-01 | Passed for tested synthetic backend cases | API-created fictional citizens registered without automatic login, signed in separately and submitted tickets 652 and 653 without routing fields. OTP verification in that combined flow used an injected provider; a separate direct live MSG91 send/verify passed. |
| AC-02 | Passed for tested synthetic backend cases | Committed text ticket 652 and voice ticket 653 each obtained a reference and pending run through the same submission endpoint before processing. |
| AC-03 | Passed for tested synthetic backend cases | New WebM ticket 1169 persisted its private original, verified Whisper Large V3 transcript and signed findings, and completed an assignment. Telugu WAV ticket 1179 persisted a verified transcript and Telugu issue-related intake; its missing location remained unresolved without assignment. OpenRouter-managed transcription routing is approved only for synthetic local development and is not provider-pinned. Human speech and broad language accuracy remain unverified. |
| AC-04 | Passed for tested synthetic backend cases | Live synthetic fixtures covered a misspelling, Telugu-script transliteration, a generated pronunciation variant, missing location and an ambiguous duplicate. Database-backed tests cover hierarchy and scoped reference lookups. These samples are not a broad accuracy benchmark. |
| AC-05 | Passed for tested synthetic backend cases | Earlier water ticket 229 and road ticket 600 selected different actual departments and eligible employees. A later read-only comparison of pinned-provider GPT-6 Luna road ticket 1130 and water ticket 1157 likewise verified distinct Roads & Drainage and Rural Water Supply departments, signed findings, observed IDs and committed employees. Transactional tests reject ineligible or stale recommendations. |
| AC-06 | Passed for tested synthetic backend cases | The citizen API returned assigned tickets 652 and 653; the assigned seeded employees retrieved their cases and dashboards. Serving tests reject unrelated access. |
| AC-07 | Passed for tested synthetic backend cases | Ticket 413 remained pending with an unresolved ambiguous location and no assignment; ticket 195 had no eligible employee. Tests cover provider and transcription failure while preserving accepted data. |
| AC-08 | Passed for tested synthetic backend cases | PostgreSQL-backed serving tests concurrently submit identical text and audio requests, verify one ticket for each idempotency key, and verify a single retained audio file; they also reject conflicting retries. Queue and checkpoint tests cover concurrent claims, lease expiry, connection loss and fencing. A targeted rerun of the serving, queue, checkpoint-fencing and routing-persistence files passed all four tests. Live text ticket 276 and audio tickets 439 and 796 resumed after natural lease expiry with one assignment each; ticket 796 used GPT-6 Luna and verified Whisper Large V3 metadata. |
| AC-09 | Passed for tested synthetic backend cases | Account, ticket, attachment and visibility denial are tested; live provider calls use fixed or hash-pinned fictional content. Current NTFS checks do not replace an ACL review on other machines. |
| AC-10 | Passed for tested synthetic backend cases | A current read of tickets 652 and 653 confirmed completed runs, one current assignment, three completed specialists, one routing audit and no active test sessions. Ticket 653's persisted transcription and all three specialist model identifiers matched the then-configured models; its reasoning model was Gemini. Their OTP provider was injected; the AI calls and PostgreSQL commits were real. Separate tickets 793 and 794 committed text and audio assignments with GPT-6 Luna for all specialists; the assigned employee's case and dashboard APIs returned 794. UI/device acceptance is outside this backend scope. |
| AC-11 | Passed for tested synthetic backend cases | Approved seeded local sign-in and its audit were checked against actual assigned tickets; tests cover disabled mode, nonlocal requests, unapproved identities, stale sessions and citizen/administrator separation. |

## 4. Next authorized integration milestone (GRP_UI)

Once backend acceptance is reviewed, the owner may authorize the separate UI implementation: match the approved FixZup prototype across applicable pages and popups, enable text/recorded audio submission without mandatory routing questions, support direct employee test login results, display real persisted status/assignment, and test actual web/mobile flows including recording permissions and failure states. Use the generated API contract and backend integration findings.

This is a cross-repository dependency, not authorization to edit GRP_UI or to mark its acceptance complete while working in GRP_AIENGINE. Read the sibling repository directly when necessary. Do not duplicate its backlog or documentation here.

## 5. Future product backlog (not authorized for initial milestone)

The following is a proposed ordering for owner review, not a commitment or a detailed specification. Each capability requires approved requirements, relevant data coverage, authorization rules and acceptance criteria before implementation.

| ID | Priority | Capability | Dependency / condition |
|---|---|---|---|
| F-01 | P1 | Employee availability, authorized work initiation, comments and richer grievance timeline | Initial assignment workflow and approved access boundaries |
| F-02 | P1 | Employee/administrator management, supervisor views and authorized reassignment | Approved official identity, roles, organizational authority and provisioning policy |
| F-03 | P1 | AI resolution planning, human review, tasks and field evidence | Approved plan lifecycle and human authority; use existing plan/task tables |
| F-04 | P1 | Citizen status notifications, resolution reporting, citizen-confirmed closure and reopening | Approved status transitions, notification consent and closure policy |
| F-05 | P2 | Priority recommendations, reminders and working-day escalation | Owner-approved urgency, calendar, SLA and escalation policy; no invented statutory deadlines |
| F-06 | P2 | Multi-department coordination and transfers | Approved responsibility and access policies |
| F-07 | P2 | Governance analytics and operational reporting | Approved metric definitions and data visibility |
| F-08 | P2 | Education, Health and wider geographic rollout | Authoritative department, employee and jurisdiction coverage in GRP_DB |
| F-09 | P2 | Cloud object storage | Approved provider and file migration, retention and access design |
| F-10 | P2 | Work orders, vendors, additional channels and government integrations | Approved domain requirements, expenditure authority and integration agreements |

## 6. Backlog maintenance

- Keep work items outcome-oriented; use the requirements and architecture for details rather than duplicating them in separate specs, plans or handoff documents.
- Record factual status changes and blockers with relevant test evidence. Do not silently change priorities, acceptance criteria or business policies.
- Add newly approved work here and update the appropriate authoritative requirements/decision documents when necessary.
- Do not create routine per-feature planning artifacts or historical status documents. Use Git history for change history and the human review report for the current implementation results.
- Stop after the authorized work and local verification; further implementation, publication and deployment require human direction.

### Current verification and limitations

The full PostgreSQL-enabled regression suite passed 188 tests after the architectural refactor. The locked environment synchronized offline, Ruff lint and format checks passed, and regenerated OpenAPI matched the application. The documented single-command loopback startup returned 200 for liveness, database readiness and integrated-worker health and shut down gracefully.

Fictional road ticket 1444 completed with a Roads & Drainage assignment and assigned-employee API verification. Fictional WebM ticket 1487 and newly transcoded, non-allowlisted audio tickets 1521 and 1647 each completed with one assignment; the private original, actual Whisper Large V3 model, transcript signature, specialist evidence, citizen activity, routing audit, checkpoint namespaces and employee API were verified. Fictional unlisted text tickets 1278, 1315 and 1520 completed with DEPARTMENT_UNRESOLVED: available seeded department descriptions did not establish responsibility for street lighting, despite scoped reference lookups. No assignment was forced.

Fictional tickets 1553 and 1679 were interrupted during specialist graphs after checkpoint context binding was added, reclaimed after natural lease expiry and resumed from persisted child checkpoints with one assignment each. Automated tests separately interrupt each specialist graph and verify both recovery without repeating the completed model step and denial if the grievance context changes. Existing PostgreSQL tests cover claim concurrency, fencing and duplicate prevention.

The owner accepts the direct live MSG91 send/verify and injected-provider registration, separate login, session and authorization integration evidence; the combined live API flow was not executed. Broad human Telugu speech accuracy, other environments' file ACLs and the separate UI/device integration remain unverified. The local database credential exposure is acknowledged and owner-managed; rotation is not claimed. Best-effort removal of recognizable contacts and labeled secrets from model context cannot identify every sensitive detail in arbitrary text or speech.

Fictional fixture-only compatibility code is confined to verification utilities. A read-only count found 35 completed and six failed historical fixture-marked runs without the current consent field; none were pending or running. Those older records remain readable but are not eligible for automatic processing under the current consent boundary. Retrying an old fixture-only audio run requires a separately reviewed non-destructive migration or a fresh consented submission because its historical transcript signature uses the prior fixture scheme. No database schema or records were changed for compatibility.

The obsolete `$p` artifact was removed after private inspection found only a BOM-prefixed single-letter shell-variable expression and no consumers. The architecture filename is correct on disk; Git retains the old index casing until the owner stages the case-only rename. The existing private environment does not currently select the approved GPT-6 Luna reasoning model; verification used a process-local override, and the owner must update that configuration privately.
