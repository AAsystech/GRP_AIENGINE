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
| B-07 | Agent contracts, registries and controlled tools | B-02, B-06 | R-05–R-07, R-11 | In progress |
| B-08 | Grievance Intake Agent | B-05–B-07 | R-05, R-12 | In progress |
| B-09 | Geography Agent | B-07, B-08 | R-06, R-12 | In progress |
| B-10 | Routing Assignment Agent and validated persistence | B-07–B-09 | R-07, R-10, R-11 | In progress |
| B-11 | Supervisor, native checkpoints and execution history | B-07–B-10 | R-05–R-07, R-10 | In progress |
| B-12 | Integrated asynchronous worker and recovery | B-05, B-11 | R-04, R-10, R-12 | Verified |
| B-13 | Citizen tracking, employee reads and API contracts | B-04, B-05, B-10 | R-08, R-09, R-11 | Verified |
| B-14 | End-to-end backend verification and review | B-01–B-13 | R-01–R-12; AC-01–AC-11 | In progress |

Current evidence: the serving FastAPI lifespan initializes the async Psycopg pool, provider clients, private storage, scoped tools, typed agent registry, native PostgreSQL checkpointer, Supervisor and integrated worker. The production selector accepts owner-bound runs with persisted citizen consent, without requiring a synthetic marker or predetermined content; without consent, the ticket remains pending. Provider prompts, prior findings, tool outputs and transcript provenance are bounded and checked; tool-observed IDs are signed and revalidated before assignment. No model response alone completes a run. Development verification uses synthetic content. Historical fixture-bound compatibility code remains to be removed.

A real OpenRouter synthetic text submission (ticket 229) and a hash-pinned synthesized audio
submission (ticket 228) each produced a committed AI-derived location, department and eligible
employee assignment. The citizen API returned each assignment. The assigned approved seeded
employee signed in through the local-only test flow in an isolated loopback process, and the
employee case and dashboard APIs returned each ticket. PostgreSQL checks confirmed one current
assignment, citizen activity, audit, hierarchical specialist executions, signed tool evidence and
separate native checkpoint namespaces. The citizen sessions used for these two fixtures were
directly inserted synthetic test sessions; they do not prove live registration or login OTP.
Windows NTFS inspection found no read grants for Everyone, Authenticated Users or Builtin Users on the four existing storage entries; other environments require their own ACL review. Failed writes now remove only their own newly created temporary file when its parent remains safe, with collision and uncertain-commit regression tests. The audio file and transcript proof were verified privately, and raw audio was not found in the
checkpoint blobs, pending writes or checkpoint JSON inspected. The earlier persisted audio responses did not supply a model identifier. A later direct fixed-synthetic transcription obtained the response generation header and, after brief indexing delay, the provider generation metadata confirmed the configured openai/whisper-large-v3 model. This direct check does not retroactively establish the model identity of earlier stored runs. Subsequent live audio ticket 466 persisted the actual matching model from generation metadata, completed with an assignment, and passed private-file, signed-transcript, audit and checkpoint-privacy verification. The provider adapter rejects reported reasoning or transcription model mismatches, records actual transcription usage where supplied, and leaves model metadata null if lookup cannot be verified. The [transcription endpoint documentation](https://openrouter.ai/blog/tutorials/transcription-on-openrouter/) describes support for zero-data-retention and data-collection preferences but not provider pinning or other per-request routing controls; there is no automatic model fallback configured. Broad Telugu transcription and wider case accuracy remain unverified. A separate live structured call identified the road-damage topic in fixed fictional Telugu text; the local configuration audit below means its previously reported GPT-6 Luna identity is not established. Corrected live ticket 309 completed all three specialists; intake identified Telugu, geography left its fictional explicit location unresolved, and routing persisted LOCATION_UNRESOLVED with the ticket pending and no assignment. This verifies that one unresolved Telugu workflow, not broad geographic or language accuracy. Live synthetic ticket 387 used a misspelled district name; Geography resolved the actual active Guntur district, and the workflow completed with a persisted assignment returned by the citizen API. Live synthetic ticket 444 named Guntur in Telugu script; Geography resolved the actual active district and the citizen API returned the resulting persisted assignment. Live synthetic ticket 413 named a village with 457 active same-name reference records and omitted a district; Geography and Routing reported LOCATION_UNRESOLVED, the run completed, and PostgreSQL retained the ticket as pending with zero current assignments. Synthetic Telugu ticket 303 failed after repeated premature unresolved decisions reached the delegation limit; Supervisor instructions and missing-specialist feedback were corrected and covered by a PostgreSQL-backed regression. The earlier failed fixture retains its historical running agent row; subsequent terminal failures now atomically mark unfinished agent executions failed, with retry and exhaustion regression coverage. Earlier synthetic attempts 187 and 188 failed during bounded routing; ticket 195
completed honestly without assignment because its selected department had no eligible official in
its incident ancestry. These labeled fixtures are retained for review.

A live MSG91 check sent one OTP to an owner-authorized test recipient and successfully verified
the code and returned contact. This was a direct provider check, not proof of the complete
registration/login API against live MSG91. Injected-provider and local PostgreSQL tests separately
cover registration, challenge binding, session and authorization behavior. Active adapter tests additionally cover an access-token verification timeout and oversized response without leaking provider values; the database-backed login test confirms provider verification failure creates no session, consumes a bounded attempt, and is audited. Employee test login
remains restricted to the pinned approved seed in an explicitly enabled local-only environment.
The isolated `scripts.verify_synthetic_identity` run also committed a labeled fictional citizen through the serving API, confirmed registration created no session, verified separate phone and email logins and email binding using an injected provider, and checked both sessions were revoked and audited. It did not send an OTP and is not evidence of live-provider registration or login.
The schema has no direct country link on geography; registration fails closed if more than one
active service country or root makes the relationship ambiguous.

Synthetic PostgreSQL tests cover concurrent claims, retry timing, lease renewal and expiry,
checkpoint recovery across an injected worker restart, stale checkpoint and business-write fencing,
transaction rollback, idempotency, actual directory and hierarchy validation, unauthorized reads, internal attachment visibility for the owner and assigned employee,
and preservation of existing assignments. The worker executor and checkpoint guard use the same
advisory-lock session for protected writes. A live synthetic Supervisor run (ticket 276) was interrupted after a specialist checkpoint.
After natural lease expiry, a fresh serving worker claimed attempt two, recovered the checkpoint,
completed the live provider workflow, and persisted exactly one assignment returned by the citizen API. The same controlled interruption and natural lease expiry were exercised with synthetic audio ticket 439: attempt two resumed the checkpoint, retained the signed transcript, verified the original private recording and checkpoint privacy, and persisted one assignment returned by the citizen API.

The current serving application no longer calls retired `grp_api` functions or imports SQLAlchemy.
Historical inventory (partly superseded by the individually reviewed cleanup below): Obsolete implementation modules and historical tests still need migration/removal. An automatic approval review rejected a broad cleanup command because it included active-looking cards, legacy modules, scripts and tests that were still referenced; that command removed nothing. The remaining legacy test imports need individual migration and the cleanup needs an approved, demonstrably safe path. GRP_UI remains
read-only and needs a separate integration: direct employee login result, verification of text/recording submission,
status polling, actual assignment display, and removal/adaptation of retired provisioning, inbox,
pre-submit AI, location-confirmation, staff-work and speech flows. The OpenAPI contract was regenerated from the serving application. The test scripts retain labeled synthetic records for review; no secrets or raw
audio are printed. The PostgreSQL-enabled suite passed 206 tests after enforcing a single reasoning provider, including the transcription routing safeguard, selector paging, identity failure paths and lifecycle failures during startup and worker shutdown. FastAPI was upgraded to 0.168.2 and Starlette to 1.11.0 after reviewing [Host-header](https://github.com/advisories/GHSA-86qp-5c8j-p5mr) and [form parsing](https://github.com/advisories/GHSA-82w8-qh3p-5jfq) advisories; sensitive validation handling uses the ASGI path and has a malformed-Host regression. The documented startup also passed database readiness and worker health after the upgrade. Ruff lint and formatting checks passed. The documented single-command startup passed local database readiness and integrated worker health checks. Full acceptance remains open.

Read-only UI source review clarifies the integration work: `app/new-grievance.tsx` already sends text or recorded audio through one submission call and stores the returned initial routing state; it does not establish that later updates are polled. `app/dev-demo.tsx`, `app/messages.tsx`, `app/staff.tsx` and `app/staff-case/[ticket_id].tsx` still call runtime-preview, message, availability or staff-work operations retired from this backend. These are static source observations, not UI or device verification; no GRP_UI files were changed.

Historical note: before retirement, the legacy cross-repository `scripts/verify_docs.py` check failed: it requires the absent `GRP_DB/docs/schema-source/README.md` and detects shared-context and manifest drift in both GRP_DB and GRP_UI. Historical original-source checks are also reported skipped where originals are unavailable. The sibling repositories are read-only in this task; their generated context was not changed and the failing check was not suppressed. The obsolete synchronization mechanism is retired; any sibling documentation changes require separate authorization.

Historical note: transcription was previously paused over provider-routing uncertainty. The owner subsequently approved OpenRouter-managed routing for authorized synthetic transcription under the restrictions in D-11; this earlier pause is superseded. The documentation test files passed 24 tests when rerun with an isolated workspace temporary directory and elevated filesystem access. An initial unisolated attempt failed with Windows temporary-directory access errors (24 failures and 23 teardown errors); this was an environment failure, not a passing result. These fixture-based tests do not resolve the live cross-repository verifier failure above.

### B-01 — Backend foundation and configuration

Implement the approved Python 3.12 / uv modular backend structure, compatible locked dependencies, centralized typed configuration and FastAPI lifespan. Replace obsolete runtime components only after reviewing their behavior and consumers. Preserve local secrets and existing human changes. Keep repository guidance concise and authoritative; retain generated contracts and tests where needed.

Acceptance:
- `uv sync --locked` succeeds; the selected LangGraph and native checkpoint packages are compatible with GRP_DB's installed checkpoint schema and strict deserialization. Review current applicable dependency advisories.
- The application uses the approved settings, existing environment credentials and documented local startup command. No credentials are tracked or logged; employee test sign-in defaults to disabled.
- No redundant runtime or mock workflow, unsupported ORM/migration dependencies or conflicting instructions remain in active use. Do not remove valid tests or required behavior to achieve cleanup.

Lifespan failure-path regressions verify that the database pool and HTTP client close if startup fails after acquisition, and that they still close if worker shutdown raises. The full PostgreSQL-enabled suite passed 183 tests after this change. The broad cleanup was rejected; separately reviewed narrow cleanup and migration are ongoing.

Pydantic was updated from 2.10.4 to 2.14.4 after reviewing its published [Fraction validation](https://github.com/pydantic/pydantic/security/advisories/GHSA-gj4f-r7mf-jjxh) and [multi-host URL validation](https://github.com/pydantic/pydantic/security/advisories/GHSA-955g-x97g-8mcp) advisories. A direct source search found no uses of those affected field types in this repository; that search does not establish the behavior of every dependency. The updated lockfile synchronized offline, the full PostgreSQL-enabled suite passed 197 tests, Ruff passed, and OpenAPI was regenerated and matched the current application. Live synthetic text ticket 1077 then completed with an assignment and GPT-6 Luna recorded for all three specialists.

On 2026-12-18, a public OSV batch check of locked PyPI package names and versions flagged the development-only pytest version for the [Unix temporary-directory advisory](https://github.com/advisories/GHSA-6w46-j5rx-g56g). Pytest was updated from 8.3.4 to 9.0.3. A second OSV batch check returned no advisory matches for the 67 locked external package/version entries; this is a point-in-time database result, not a guarantee of security. The lockfile synchronized offline, Ruff passed, and all 197 PostgreSQL-enabled tests passed with the updated pytest version.

A local literal-value check compared readable changed and untracked text files against configured key, password, secret and token values of at least 12 characters, including the decoded database URL password, without printing those values; no matches were found. This limited check does not establish that every possible encoding, shorter secret, ignored file or prior output is free of sensitive data. The current GRP_DB and GRP_UI working trees are clean, and GRP_AIENGINE has no staged changes.

After the lifecycle and selector changes, the documented single-command Uvicorn reload startup was exercised on an isolated loopback port with external provider credentials disabled for the process. Liveness, database readiness and integrated-worker health each returned HTTP 200; Ctrl+C produced the server's completed graceful-shutdown message. This local health check does not exercise provider connectivity.

Historical inventory (partly superseded by the individually reviewed cleanup below): Cleanup dependency inspection: importing `grp_app.main` did not load `sqlalchemy`, `grp_app.database`, `grp_app.citizen_identity`, `grp_app.providers_legacy`, `grp_app.intake_ai` or the legacy `grp_app.agents.workflow`. This import-time observation does not prove that every script or historical test is independent of them. In particular, `tests/test_providers.py` still imports the legacy provider; the three `scripts/test-persistent-*.py` scripts still import legacy database or identity code; while the retired `scripts/test-openrouter-synthetic.py` and `scripts/probe-msg91-empty-recipient.py` have since been individually reviewed and removed after equivalent active coverage was checked. The resolution-planning agent and historical AI graphs also reference those modules. These consumers must be evaluated and their valid coverage migrated before any approved removal; this inventory is not authorization to bypass the rejected cleanup.

Identity-key validation and MSG91 widget contract coverage have been migrated from the historical provider test to the active Stage 2 configuration and asynchronous MSG91 tests. The active key tests now cover decoded lengths around 32 bytes and every pair of reused keys; MSG91 tests check send, retry, verification, access-token binding and sanitized errors. Other historical provider coverage remains in place. The full PostgreSQL-enabled suite passed 189 tests after the migration; repository-wide Ruff checks passed.

The legacy integration-switch configuration test now targets the serving configuration and provider boundaries. It verifies that retired approval and base-URL switches cannot configure the active application, each identity key is required, an unconfigured OpenRouter client makes no request, and the configured reasoning endpoint is the approved OpenRouter URL. The separate privacy-boundary test still verifies that retired approval flags cannot authorize citizen content. All 59 targeted configuration, provider and privacy tests passed, and repository-wide Ruff checks passed.

The historical registration provider-failure diagnostic test now runs against the serving API and actual PostgreSQL transaction instead of legacy citizen-identity code. It verifies the fixed category, HTTP status, challenge correlation ID and failure audit while checking profile and contact values are absent from logs. The current adapter intentionally does not infer a business status from an unread HTTP error body. All 23 targeted registration and provider tests passed after migration.

The historical fixed-word diagnostic marker check now exercises the active MSG91 adapter. Explicit provider rejections retain only allowlisted diagnostic words, never provider-supplied identifiers; logs still emit only the fixed category, status and correlation ID. The full PostgreSQL-enabled suite passed 196 tests after the migration, and Ruff lint passed.

Historical (superseded by the owner-approved synthetic-only transcription revision below): The current OpenRouter tests additionally verify the transcription endpoint, authentication header, exact WebM audio payload, Telugu language hint and rejection of an empty transcript; all 21 focused provider tests passed. The historical transcription test remains while its prior provider-routing expectations are reviewed against the current endpoint's documented limitations, so this partial coverage migration does not claim an equivalent provider-pinning capability.

Historical (superseded by the owner-approved synthetic-only transcription revision below): Material routing discrepancy: the approved architecture forbids automatic provider fallback. OpenRouter's [transcription documentation](https://openrouter.ai/blog/tutorials/transcription-on-openrouter/) states that the endpoint load-balances across available providers and does not apply per-request `only` or `allow_fallbacks` controls. `zdr` and `data_collection` still apply, and all live audio sent so far was an explicitly authorized, hash-pinned synthetic fixture, but this does not prove the approved no-provider-fallback invariant. B-06 remains in progress pending an owner-approved solution that preserves the architectural requirement; do not interpret the successful synthetic calls as authorization for real citizen content or proof of provider pinning.

Reasoning requests now explicitly select one provider using OpenRouter's [provider allowlist](https://learn.openrouter.ai/courses/control-routing/provider-selection), with fallback disabled and the existing privacy filters retained. The default is the `openai` provider for GPT-6 Luna; an optional single-slug override is documented for deliberately configured alternative models. Live synthetic ticket 1130 committed an assignment with GPT-6 Luna and OpenAI recorded for all three specialists, and a separate native tool-call check succeeded. The full PostgreSQL-enabled suite passed 206 tests after this change. The local `.env` still selects Gemini and was not edited; normal startup needs the owner's private model configuration correction.

A subsequent read-only check of ticket 1130 verified its signed specialist findings, tool-observed geographic, department and employee IDs against the committed assignment, citizen-visible activity, routing audit and separate checkpoint namespaces. The assigned seeded employee also retrieved the case and dashboard through the local API. The original synthetic submission check returned the assignment through the citizen API; these are backend checks, not UI acceptance.

Historical (superseded by the owner-approved synthetic-only transcription revision below): The historical reasoning-routing test has been migrated to the active provider tests, which check the single configured provider, disabled fallback, zero-retention and no-collection request fields, and malformed structured output. All 34 targeted provider and privacy tests passed after removing the duplicate legacy reasoning test. The historical transcription and speech tests remain for their unresolved or deferred behavior.

Historical (superseded by the owner-approved synthetic-only transcription revision below): The serving provider now fails closed before a transcription request while that route cannot be verified. The worker leaves newly submitted recordings pending rather than claiming them for an unavailable transcription route; previously signed transcripts remain eligible for recovery. Protocol and metadata tests explicitly simulate a verified route only with an in-memory mock transport. Earlier successful live audio runs are historical evidence and do not mean new audio processing is currently enabled. Twenty-five targeted privacy, provider and selector tests passed after this safeguard.

Historical (superseded by the owner-approved synthetic-only transcription revision below): A subsequent rollback-only PostgreSQL regression confirmed that an unsigned recording remains pending with its original bytes intact, while a run with an already signed transcript remains selectable without enabling transcription. The 23 targeted audio privacy and provider tests passed; the transcript used in this regression was created through an injected mock transport.

Historical (superseded by the owner-approved synthetic-only transcription revision below): The current [Whisper model listing](https://openrouter.ai/openai/whisper-large-v3) names multiple providers, so a single-provider route cannot be inferred from the catalog. OpenRouter documents account or API-key [provider-allowlist guardrails](https://openrouter.ai/docs/guides/features/guardrails/overview), which may be relevant, but the effective account settings, endpoint-specific enforcement and compatibility with the shared reasoning key have not been verified. No account settings, guardrails or credentials were changed; a transient catalog listing is not a fail-closed guarantee.

OpenRouter's [guardrail API documentation](https://openrouter.ai/docs/api/api-reference/guardrails/get-guardrail) states that inspecting a guardrail requires a management key; its [current-key endpoint](https://openrouter.ai/docs/api/api-reference/api-keys/get-current-key) documents key usage information rather than effective provider allowlists. No management credential was requested or used. Owner-side inspection of the effective policy and confirmation of transcription-endpoint enforcement are still needed before treating an account guardrail as a verified solution.

### B-02 — Consolidated database access and transactions

Implement asynchronous Psycopg connections and repositories using actual GRP_DB SQL, reference data and privileges. Replace legacy schema and function calls with approved services and repositories. Keep SQL parameterized, schema-qualified and transactionally scoped. Provide authoritative hierarchy, department, designation and employee lookups.

Acceptance:
- Runtime uses the local `grp_dev` database and `grp_app` role; no backend DDL, automatic checkpoint setup, hosted database access or sibling repository modifications.
- Real PostgreSQL integration tests verify repository reads/writes, rollback, hierarchy and employee eligibility data, and append-only audit behavior.
- No legacy schema dependencies remain in the supported initial runtime; database readiness is truthful.

B-02 evidence: the serving paths use the local Psycopg pool and consolidated schemas, and readiness checks the existing schema without runtime setup. PostgreSQL integration tests exercise transactional writes and rollback, geographic hierarchy, employee eligibility and audit insertion. A role privilege check verifies INSERT but not UPDATE or DELETE on the audit table. The supported runtime has no imports of the legacy ORM or calls to retired database functions; obsolete non-serving modules remain a separately tracked cleanup item.

### B-03 — Passwordless identity, profiles and sessions

Reuse and adapt the MSG91 integration for mobile registration, separate login, email verification, permitted profile changes, language preference and logout. Use the existing account, challenge and session tables. Official authentication uses authorized email, not a personal mobile number alone. Preserve authorized administrator identity and access.

Acceptance:
- India/US mobile input handling, registration without automatic login, separate login and profile operations work against local records.
- Email is independently verified and securely bound to the current account/contact before email login; ambiguous identities fail closed. No implicit account creation or role linking during login.
- OTP expiry, binding, attempt/resend limits, replay prevention, opaque token digest storage, session expiry/revocation and unauthorized access tests pass. Verify actual permitted MSG91 operations separately from injected provider tests.

B-03 evidence: the actual MSG91 provider sent and verified one owner-authorized OTP in a direct check. Separate PostgreSQL-backed API tests cover India/US contacts, challenge and account binding, expiry, retries, replay, email binding, sessions, revocation and denied access. Committed labeled synthetic citizens completed registration without automatic login, separate phone and verified-email logins, and session revocation through the actual API using an injected provider. They submitted text ticket 652 and audio ticket 653, which received real AI-derived assignments returned by citizen and assigned-employee APIs; signed model and tool evidence matched the database. Ticket 653 also passed private-recording, transcript, audit and checkpoint-privacy checks. Full registration/login against live MSG91 was not exercised and remains a live-provider verification limitation.

The historical uncertain-provider verification behavior is now implemented in the active MSG91 and identity services. An explicit provider rejection remains retryable within the existing attempt limit; a timeout, malformed response or failed identity binding after an OTP may have been consumed marks the challenge `UNCERTAIN`, records the failure audit and prevents replay. A rollback-only PostgreSQL login test verifies no session is created and the provider is called only once; registration and email-link API tests also verify uncertain challenges cannot be reused. Eleven targeted identity and provider tests passed, and the earlier full suite passed 191 tests before the additional registration/email assertions.

Provider-send failure now marks the challenge failed and inserts a sanitized `IDENTITY_SEND_FAILED` audit event in the same database transaction. A rollback-only PostgreSQL test verifies the failure state, audit attribution and absence of provider diagnostics or contact information in captured logs; the 11 targeted identity and provider tests and the full 191-test PostgreSQL-enabled suite passed after the change.

The active MSG91 adapter also preserves the historical fixed diagnostic categories for explicit provider rejections without retaining or exposing provider response text. The migrated category cases and a response containing synthetic contact and OTP data passed, as did the full 193-test PostgreSQL-enabled suite after the change.

Provider-send failure diagnostics now log only a fixed category and challenge correlation ID alongside the persisted failure audit. A PostgreSQL-backed regression injected private provider text and verified the category and correlation ID while checking that the response text, contact, OTP and provider reference were absent from captured logs. The full PostgreSQL-enabled suite again passed 193 tests after this change.

MSG91 HTTP errors now preserve the numeric status and a fixed authentication, rate-limit or unavailable category without reading or retaining the response body. Tests cover 401, 429 and 503 responses and sanitized logs. The historical HTTP rejection test was migrated to the active adapter: it verifies rejection, status, category and non-disclosure of response data. The active adapter does not infer a separate business status from an unread error body. All 22 focused current and historical provider tests passed after this migration; the earlier full PostgreSQL-enabled suite passed 197 tests, with repository-wide Ruff checks passing.

Further rollback-only API tests verified send-failure audit records for registration, where the challenge has no account yet, and authenticated email linking, where the challenge is account-bound. The seven login and registration tests passed after these assertions were added; registration preserved its non-enumerating response and email linking returned a sanitized unavailable response.

The same injected-OTP registration, separate phone/email login and submission flow was repeated with the approved GPT-6 Luna reasoning model in ticket 795. The citizen and assigned employee APIs returned its committed assignment, all three specialist executions recorded GPT-6 Luna, and the synthetic sessions were revoked. This does not replace a live MSG91 end-to-end registration/login test.

### B-04 — Local employee sign-in and authorization

Implement the approved isolated development-only direct official email sign-in for the explicitly approved seeded employee directory. Use normal authenticated sessions and server-side access checks; retain separate normal official email OTP authentication. Scope administrative access to approved functions.

Acceptance:
- An approved eligible seeded employee can sign in with the flag explicitly enabled in the isolated loopback environment, using the existing user ID without OTP, verification mutations or elevated rights; audit the test authentication method.
- Disabled mode, unauthorized environment, unknown/unapproved account, citizen/admin bypass and stale development sessions are denied. Disabling the feature invalidates its sessions for access.
- Citizen, employee and admin permissions are independently enforced; ticket and file access is checked against actual ownership/assignment and visibility.

B-04 evidence: the approved seeded employee sign-in test checks the existing user identity, unchanged role and verification fields, an audited DEV_EMPLOYEE session, and denial when the mode or local boundary is invalid. PostgreSQL-backed tests deny unapproved, citizen and administrator bypass, reject stale sessions, and verify separate administrator, citizen and employee access. The assigned seeded employees for synthetic tickets 228 and 229 retrieved their own cases and dashboards, with corresponding local sign-in audit records; unrelated and internal attachments are denied.

### B-05 — Private file storage and durable grievance submission

Implement the local storage service and single text/voice grievance submission API. Use the Git-ignored repository-root `storage/` directory, generated file names and existing attachment references. Validate content, size and storage path. Keep original files available for retries. Create ticket, initial activity, attachment metadata and pending run transactionally after safe file storage.

Acceptance:
- A valid text or audio submission returns a persisted unique reference before any AI response; no required manual routing fields or clarification.
- Original audio and metadata are retrievable only through authorized operations. Invalid file, oversized request, traversal and failed-registration cleanup tests pass; interrupted file writes/orphans have a safe handling path.
- Identical retries return the same ticket, conflicting reuse is rejected and distinct valid submissions create distinct tickets. Concurrent retries do not duplicate accepted records.
- Lack of external processing authorization or provider availability does not prevent valid durable registration.

B-05 evidence: the local PostgreSQL serving test verifies durable text and audio submission, distinct submissions, concurrent idempotent retries, registration with the AI provider unavailable, private-file authorization and visibility. Storage tests cover malformed media, size/duration limits, traversal, failed-write cleanup and uncertain commits. A live synthetic audio restart retained the private original. NTFS permissions must be independently checked in each deployment environment.

### B-06 — OpenRouter provider integration

Use one asynchronous shared OpenRouter client, GPT-6 Luna for reasoning and Whisper Large V3 for audio transcription. Validate structured outputs and native tool requests; preserve approved provider privacy restrictions, timeouts, retry bounds and sanitized diagnostics. No automatic model fallback or runtime fake provider.

Acceptance:
- Provider interface tests exercise structured responses, tool requests, malformed results, transcription, timeout, rate limit and privacy-denied cases.
- With authorized synthetic inputs and available credentials, verify actual model IDs, supported tool/structured output behavior, compatible privacy-restricted routes and audio formats. A client consent flag alone is not sufficient authorization to transmit real content.
- No secrets, unnecessary personal data or raw audio in logs; process ordinary citizen content only with persisted consent and required provider privacy controls.

B-06 evidence: live fixed-synthetic checks exercised structured output and tool calls, and verified Whisper Large V3 transcription and generation metadata for WAV and WebM. The actual audio workflow for ticket 466 persisted the verified transcription model. A subsequent configuration audit found the local environment explicitly selects `google/gemini-3.8-flash`; persisted specialist records for tickets 229, 466, 652 and 653 confirm that model was used. Earlier claims that those configured-model checks verified GPT-6 Luna were incorrect; GPT-6 Luna requires a separate explicit live check. The approved configuration permits deliberate model overrides; no existing local settings or credentials were changed. Provider tests cover malformed responses, timeouts, rate limits, privacy failures, bounded retries, model mismatches and exact audio authorization. OpenRouter's transcription endpoint supports the configured privacy preferences but does not expose provider pinning; no model fallback is configured. When generation metadata is unavailable the recorded model stays null rather than being inferred.

Subsequent live runs set `OPENROUTER_REASONING_MODEL=openai/gpt-6-luna` only in their process environment. Ticket 792 persisted that model for the Supervisor and all three specialists, exercised native tools, and completed with an unresolved location and no assignment. Ticket 793 used the same model across all three specialists and completed with one persisted assignment for an explicitly located synthetic road case. Ticket 794 likewise recorded GPT-6 Luna for all three specialists and committed one assignment for an explicitly located synthetic audio case; a read-only check verified its hash-pinned private file, signed transcript and specialist findings, observed tool IDs, activity, audit, separate checkpoint namespaces and absence of raw audio in inspected checkpoint state. The transcription model metadata for that particular run was not supplied. The local `.env` still selects Gemini and requires private owner editing to use the approved default in normal startup.

Live synthetic audio ticket 796 was interrupted after a specialist checkpoint and recovered on attempt two after natural lease expiry. It reused the signed transcript and checkpoint, committed one assignment, and passed the private-file, signed finding, tool evidence, audit and checkpoint checks. PostgreSQL records identify Whisper Large V3 for its transcription and GPT-6 Luna for all three specialists.

### B-07 — Agent contracts, registries and controlled tools

Implement typed invocation/result contracts, Python agent registry and shared tool registry. Provide only needed tools for current agents, backed by shared services and repositories. Keep specialist prompts, skills and state within their own packages.

Acceptance:
- Agents can be invoked independently and discover only their permitted capabilities; the registry enforces tool permissions, argument validation, execution scope and bounded results.
- Location, hierarchy, department, designation, employee and jurisdiction tools return actual database records, not invented values. No arbitrary SQL, unrestricted reads or model-authorized protected writes.
- Tests reject unauthorized tools, invalid arguments and unrelated citizen data access.

B-07 evidence: independent invocation tests exercise all four approved agents with their own typed result schemas and scoped tool permissions. PostgreSQL-backed tool tests verify actual geographic, department, designation, employee and jurisdiction records, reject unauthorized operations and invalid arguments, and fence access to unrelated runs. Live synthetic executions additionally persisted signed tool evidence for selected reference IDs.

### B-08 — Grievance Intake Agent

Implement multilingual grievance understanding and transcription within the Intake Agent. Produce typed original/derived results, meaningful title/summary, dynamic category and relevant location clues without assigning a department or employee.

Acceptance:
- Synthetic English and Telugu text and permitted audio produce useful supported results; original submission/transcript remains distinct from AI-derived summary.
- No hardcoded category master, keyword classification, invented facts or mandatory clarification. Invalid and uncertain outputs are handled truthfully.
- Validated intake results persist safely; transcription failure retains the original recording and ticket.

B-08 evidence: live synthetic English text (229), Telugu text (309) and audio (466) produced intake findings with the expected issue concepts and persisted title, summary and category separately from original text or transcript. A PostgreSQL-backed failure regression confirms a rejected transcription leaves the ticket, original attachment reference and source bytes available. This does not establish Telugu speech accuracy, which remains an end-to-end coverage gap. New Telugu synthetic ticket 1179 subsequently persisted verified Whisper transcription and Telugu issue concepts, with missing location unresolved. This is not representative human speech.

Telugu audio limitation: two locally synthesized eSpeak NG versions of the fixed fictional Telugu text, at normal and slower rates, and an offline Piper neural Telugu voice all received HTTP 200 with an empty transcription when sent with a Telugu hint. The Piper sample without a language hint produced nonempty text that did not contain the expected issue concept or Telugu script; the metadata lookup did not verify that request's model. These are negative results for the tested synthetic voices, not evidence about all Telugu speakers. An independent local Whisper base diagnostic also produced nonempty outputs without Telugu script or the expected issue concept for the two tested synthetic voices. This does not establish whether the fixtures or the live provider are responsible. A representative authorized Telugu recording or a suitable local voice is still needed to evaluate speech accuracy. The offline Piper fixture used the Venkatesh voice trained by PravalX on the CC-BY-4.0 AI4Bharat IndicVoices-R dataset; its model and synthetic audio remain in ignored local storage and are not backend dependencies.

A shorter fixture generated offline with Piper's checksum-verified [Padmavathi Telugu voice](https://huggingface.co/rhasspy/piper-voices/blob/7a6c333ec560f0e688371adc2fbb7bbe105028c6/te/te_IN/padmavathi/medium/MODEL_CARD) was also checked with the local Whisper base model. It produced no Telugu script or expected issue term in that local diagnostic. This negative diagnostic does not establish a live-provider defect. The Padmavathi voice was trained by PravalX on AI4Bharat IndicVoices-R (CC-BY-4.0); the downloaded model and audio remain ignored local test artifacts.

Subsequent live testing of that shorter voice did produce a Telugu transcript with an expected road/pothole term and verified Whisper metadata. Ticket 688 persisted that transcript, but it omitted the spoken fictional place and the routing agent reached its call limit; the ticket was not assigned. A separate location-free Telugu audio fixture produced an issue-related Telugu transcript and derived title, summary and category (tickets 689 and 715). Both completed pending with `LOCATION_UNRESOLVED` and no assignment. For ticket 715, Intake marked a phrase meaning fictional or imaginary road as an explicit location, while explicitly recording uncertainty about whether it was a named road or a placeholder; Geography likewise recorded that ambiguity. The conservative unresolved result avoided a fabricated assignment, but this classification remains an accuracy gap even after the field description and prompt were clarified. No conclusion about broad Telugu speech accuracy should be drawn from these samples.

A cleaner synthesized Telugu recording omitted the ambiguous fictional-place modifier. Live ticket 766 correctly recorded no explicit incident location, used the registered area as an assumption and persisted an assignment, but its configured reasoning model was Gemini. A second run of the same recording with GPT-6 Luna (ticket 792) produced useful Telugu intake findings and correctly recorded no explicit location; Geography initially recorded a registered-area assumption, while Routing declined to assign on that basis and subsequent investigation left the case unresolved. Both results are retained as actual observations, not proof of broad speech or routing accuracy.

These fixed synthetic English and Telugu examples meet the stated Intake acceptance checks, including preservation of uncertainty and the original audio. The ambiguous fictional-road example and speech variation remain limitations, rather than evidence of broad language accuracy.

### B-09 — Geography Agent

Implement autonomous bounded geographical investigation using the actual hierarchy, search tools, alternate spellings, transliteration and registered geography context. Record provenance and material uncertainty.

Acceptance:
- Representative synthetic inputs exercise misspelling, pronunciation/transcription variants, transliteration, duplicate names, parent-child relationships and missing incident location.
- Supported matches return real geographic IDs; missing location may use an explicitly recorded registered-address assumption. Conflicting or irreducibly ambiguous locations remain unresolved rather than being silently replaced.
- No hardcoded location list or single exact-string lookup requirement; bounded tool use and deterministic ID validation are tested.

B-09 evidence: live synthetic ticket 569 omitted an incident location; Intake recorded no explicit location, Geography recorded `registered_assumption`, and the selected database area matched the registered area. Separate live fixtures exercised misspelling, Telugu-script transliteration and an irreducibly ambiguous duplicate name. A locally generated pronunciation-variant audio fixture (ticket 626) was transcribed with the reference spelling, resolved to the actual district, and completed with one assignment; the private audio hash, transcript signature and tool-observed location were verified. The provider did not report verified model metadata for that individual request, so its model remains unset. Hierarchy and bounded-tool behavior are covered by PostgreSQL tests.

### B-10 — Routing Assignment Agent and validated persistence

Implement autonomous department and employee discovery using actual reference data, designations and jurisdictions. Validate recommendations in deterministic business services; persist real assignment snapshots, current routing outcome and applicable activity/audit in protected transactions.

Acceptance:
- Representative supported grievances result in an appropriate existing department and employee selected through AI tool use, without predefined mapping or ranking rules.
- Reject fabricated IDs, inactive/unavailable/ineligible employees, wrong department or jurisdiction, stale ownership and conflicting assignments.
- No eligible recipient or unsupported department produces an honest pending/unresolved outcome. Persisted valid recommendations and rationale remain distinct from completed assignment. Replay cannot create duplicate current assignments or overwrite newer authorized decisions.

B-10 evidence: live synthetic water ticket 229 selected Rural Water Supply and road ticket 600 selected Panchayati Raj Engineering, with actual eligible employee assignments. The road result matched certified specialist findings and tool-observed department and employee IDs. Ticket 195 demonstrated a truthful no-eligible-employee outcome. PostgreSQL routing tests reject fabricated, inactive, unavailable, wrong-department or wrong-jurisdiction recipients and stale leases, and cover replay and preservation of existing assignments.

### B-11 — Supervisor, native checkpoints and execution history

Implement the main LangGraph decision/delegation/evaluation loop, with independent specialist invocations and per-invocation specialist persistence. Use native PostgreSQL checkpoints, one thread per run and hierarchical execution records. Keep runtime dependencies outside state and enforce bounded execution.

Acceptance:
- Supervisor can choose valid specialists, request further investigation, evaluate typed results and finalize only an actually persisted outcome; no rigid agent sequence or unlimited loops.
- Existing checkpoint tables are used without runtime schema setup; checkpoint state is minimal and serializable, with strict deserialization and no raw audio/secrets.
- Real PostgreSQL tests demonstrate checkpoint recovery, hierarchical execution observations, bounded delegation and idempotent replay. Provider traces and decision summaries are appropriately sanitized.

B-11 evidence: the real Supervisor graph tests exercise dynamic delegation, bounded correction of missing or unobserved findings, hierarchical execution records and checkpoint replay. PostgreSQL fencing tests reject stale checkpoint writes; live synthetic text and audio interruptions recovered native checkpoints and reused completed specialist records. The audio verification checked checkpoint blobs, pending writes and JSON for raw recording bytes.

### B-12 — Integrated asynchronous worker and recovery

Start and stop the asynchronous worker through FastAPI lifespan. Use `grp.ai_runs` as the durable queue, atomic claims, lease renewal, stale-owner fencing, exclusive checkpoint-thread execution and bounded retries. Preserve ticket and processing state through restart. Keep worker and API responsibilities distinct within one serving process.

Acceptance:
- The documented single backend command starts API and worker; API remains responsive during AI processing. Worker health reflects actual task state.
- Test concurrent claim, lease renewal/expiry, interrupted execution, retry scheduling, attempt exhaustion and exclusive checkpoint execution including old-worker connection loss. Demonstrate that stale execution cannot write checkpoints or protected business data; fail closed if this cannot be demonstrated.
- Transient failures retry within bounds; unresolved business outcomes are not retried indefinitely. No lost accepted ticket, duplicate active assignment or fabricated success after recovery.

B-12 evidence: the documented single-command startup passed database and worker health checks. PostgreSQL queue and fencing tests cover concurrent claims, renewals, expiry, retries, exhaustion, lost checkpoint connections and protected-write fencing. Live synthetic text and audio workers resumed after natural lease expiry and committed one assignment each; citizen API polling remained responsive while processing. A transient provider failure that exhausts the current agent invocation during an internal retry is now classified as retryable, while the persistent run-wide model-call limit remains terminal; focused tests cover both paths without increasing either budget.

The authorized-synthetic selector now advances through bounded pages and wraps, preventing a page of invalid markers from indefinitely hiding a later valid run. A rollback-only PostgreSQL test exercised 101 invalid markers followed by a valid signed run and verified that a targeted lookup does not disturb page progress. Afterward, live synthetic ticket 864 completed with a persisted assignment and GPT-6 Luna recorded for all three specialists. The full PostgreSQL-enabled suite passed 184 tests after this change; repository-wide Ruff lint and format checks passed.

After reasoning was restricted to a single provider, live synthetic text ticket 1157 was interrupted after a specialist checkpoint. It recovered after natural lease expiry on attempt two, reused the checkpoint and committed one assignment. PostgreSQL recorded GPT-6 Luna and OpenAI for each of the three completed specialists.

### B-13 — Citizen tracking, employee reads and API contracts

Expose persisted ticket list/detail, assignment name/designation, meaningful processing status, appropriate citizen-visible activities and authorized employee dashboard/detail. Preserve compatible existing API fields; identify incompatible frontend contracts. Export the generated OpenAPI specification.

Acceptance:
- Citizen reads only their own tickets and sees actual persisted assignment data; pending/failed states and nullable derived fields remain truthful.
- Authorized employees retrieve their own actual assignments, including accounts that received a ticket before their first login. Unrelated access and private/internal field leakage are denied.
- OpenAPI matches the running implementation. Record UI integration changes for direct employee login, status polling, recording/submission and retired/deferred endpoints; no GRP_UI changes in this backend scope.

B-13 evidence: synthetic text and audio assignments were returned from citizen and assigned-employee APIs against committed PostgreSQL records. Serving tests cover pending states, cross-account denial, current-assignment access, revoked assignment, and internal attachment visibility. A PostgreSQL-backed regression confirms a newer unrelated AI workflow cannot replace the grievance's processing status. Regenerating `contracts/openapi.json` from the current application produced an identical file; the separate GRP_UI integration changes are recorded above.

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

Historical note, superseded by the owner-approved amendment above: The project is not ready for final acceptance while B-01 cleanup and the full live MSG91 registration/login API path remain open. The owner-approved synthetic-only transcription route has been exercised; real citizen transcription remains blocked pending separate approval. Representative human Telugu speech remains unverified. Synthetic speech, the direct MSG91 provider operation and the injected-provider API flow are reported separately.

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

Historical note, superseded by the owner-approved amendment above: Cross-cutting future decisions: real citizen external AI processing requires approved privacy authorization and applicable consent; official identity assurance, retention, operational authority and any hosted or production rollout require separate human approval. These are release boundaries, not optional safeguards to postpone when processing real data. Do not implement speculative infrastructure or claim production readiness based on local synthetic tests.

## 6. Backlog maintenance

- Keep work items outcome-oriented; use the requirements and architecture for details rather than duplicating them in separate specs, plans or handoff documents.
- Record factual status changes and blockers with relevant test evidence. Do not silently change priorities, acceptance criteria or business policies.
- Add newly approved work here and update the appropriate authoritative requirements/decision documents when necessary.
- Do not create routine per-feature planning artifacts or historical status documents. Use Git history for change history and the human review report for the current implementation results.
- Stop after the authorized work and local verification; further implementation, publication and deployment require human direction.

### Owner-approved synthetic transcription revision and current evidence

Historical note, superseded by the owner-approved amendment above: The owner approved OpenRouter-managed inference-provider routing for synthetic local transcription with zero-data-retention and denied data collection; model fallback is disabled and returned model metadata must match Whisper Large V3. Reasoning remains pinned to OpenAI GPT-6 Luna without fallback. No authorization for real citizen content is implied. Ticket 1164 exposed a WAV-only persistence restriction, which was fixed and covered for WAV and WebM. Ticket 1169 subsequently completed with an assignment and verified citizen and employee views. Telugu ticket 1170 exposed disagreement over an assumed registered location; the fix preserves the signed assumption while allowing the routing agent to return LOCATION_UNRESOLVED. Ticket 1179 completed with that safe unresolved outcome and no assignment. These are synthetic fixtures, not human-speech or broad accuracy validation.

The retired standalone worker entry points and two legacy diagnostic scripts were removed in individually reviewed narrow groups. The old LangGraph guide now points to the active architecture and development guidance. Remaining historical consumers and documentation require further review; no sibling repository was changed.

Additional seeded-department verification: synthetic administration ticket 1184 committed an assignment to Panchayati Raj Administration and the assigned employee case and dashboard APIs passed. Tickets 1180?1183 selected Sanitation & Solid Waste Management, Rural Housing, MGNREGS / Rural Employment, and Revenue & Local Taxes respectively but remained pending without assignments; these do not establish assignment coverage for those departments. The previously verified road and water assignments remain separate evidence.

The individually reviewed cleanup additionally removed the three obsolete UI/database-function smoke scripts, the superseded SQLAlchemy citizen identity, database, settings and workflow modules, and disconnected old graph/node entry points. SQLAlchemy and its unused greenlet dependency were removed from the lockfile. The active serving integration and synthetic citizen/employee checks retain backend coverage; device/UI acceptance remains future work. Deferred resolution-planning material, legacy support it still references, and other historical documentation remain for further reviewed cleanup. No sibling repository files were changed.

Final local verification after the reviewed runtime cleanup: the complete PostgreSQL-enabled suite, including the opt-in serving integration test, passed 182 tests; repository-wide Ruff lint and format checks passed. The locked environment synchronized offline, the regenerated OpenAPI artifact matched the current application, and source search found no SQLAlchemy or grp_api references in active Python application, scripts or tests. The sibling working trees were clean and no implementation changes were staged at the time of inspection.

A separately requested removal of the GRP-011/GRP-012 historical workflow specifications and their index was rejected by automatic approval review because GRP-012 was considered potentially canonical. No files in that proposed group were deleted. Preserve them pending owner review and approval; remaining historical documentation and deferred resolution-planning support also remain.

Current amendment implementation: submission consent is persisted with each AI run and checked before selection and during execution; absent consent leaves the ticket pending. New fictional ticket 1278 had no fixture marker, was processed with GPT-6 Luna and completed with DEPARTMENT_UNRESOLVED. The combined live MSG91 registration/login flow remains unexecuted but its existing evidence is accepted by the owner. Automatic approval review rejected deletion of agent cards and competing top-level skill files, and separately rejected deletion of the deferred resolution agent and legacy provider/registry modules; those files remain intact pending owner review.


Amendment verification: consented fictional WebM ticket 1282 completed without a synthetic marker and committed one Rural Water Supply assignment. Its private original, signed transcript, model metadata (`openai/whisper-large-v3`), specialist tool evidence, reasoning model, assignment, citizen activity, routing audit, checkpoint namespaces and employee API were verified. Earlier attempts 1279 and 1281 failed during the new nested-subgraph durability integration; their originals remained registered, the defect was corrected, and 1282 is the subsequent successful run. Fresh unlisted fictional text tickets 1278 and 1315 completed with DEPARTMENT_UNRESOLVED and no assignment. A full PostgreSQL-enabled run passed 185 tests with two LangGraph warnings about async durability on uncheckpointed nested specialist graphs; the parent supervisor and execution history retain checkpoint/recovery controls. Ruff passed and the regenerated OpenAPI artifact matched the application.

Architecture remains incomplete: the fixture-bound compatibility policy, selector and tests are still present even though the serving worker uses consent-based processing; historical specifications, deferred resolution-planning files, old provider/registry and agent card/top-level skill files remain after automatic deletion review rejected the requested exact groups. The Supervisor has moved into its agent directory, specialist investigation is outside the OpenRouter adapter, Geography and Routing Assignment own subgraphs, workers are under runtime, and schemas, authorization dependencies and geography routes are separated; other API routes and service boundaries still need modularization. Best-effort redaction of recognizable contacts and labeled secrets is not a guarantee that all sensitive content can be identified in arbitrary text or speech.
