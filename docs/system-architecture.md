# GRP technical architecture and engineering playbook

**v0.1 | Direction approved by project owner 2026-11-29; validation and government approvals pending**

Decision status: the project owner approved the overall technical direction represented by ADR-001 through ADR-012 on 2026-11-29. This does not complete technology validation or select/approve cloud, hosting, identity or model providers. The BRD v1.0 remains a draft and is not approved government policy. Project-owner-approved PoC directions for D-01 through D-25 supplement the BRD and are recorded in `docs/requirements/open-decisions.md`; they are not formal government policy approvals. Fixed resolution SLA targets are deferred. Working-day exclusions and five-working-day escalation are approved PoC directions, with implementation details still pending. Government, security and privacy approvals, and technology validation remain pending as applicable. Other values and examples in this proposal remain illustrative unless separately approved.

GRP-004 / DEV-01 local validation (2026-12-05): Python 3.12.14 with uv, FastAPI 0.115.6, Pydantic Settings 2.16.4, LangGraph 0.2.60, PostgreSQL 17.6, Liquibase Community 4.31.1, Expo SDK 58.1.1, Expo Router 58.0.34, React Native 0.88.1, React 19.3.0, React Native Web 0.21.4, Node 22.19.0, TypeScript 6.0.3 and swagger-typescript-api 13.15.0 passed local checks listed in docs/specs/GRP-004-application-runtime/verification.md. AC-01 through AC-12 and AC-14 through AC-17 passed local checks. AC-13 Android device execution remains deferred as a non-blocking activity accepted by the project owner; AC-18 was accepted by the project owner following successful final GitHub technical review on 2026-12-06. This evidence covers only the disposable local runtime and does not complete ADR validation, government/security approval or production readiness.

## 1. Scope, evidence and architectural drivers

Sources: `GRP_BRD.pdf` (47 pages), historical `schema.sql` (PostgreSQL schema-only snapshot), and `# GRP Application - prompt.txt` (17 requested deliverables). The owner-approved sole starting database baseline for future work is now `GRP_DB/baseline/schema.sql` (PostgreSQL 17.12, pg_dump 18.3); its SHA-256 and source authority are recorded in `docs/requirements/source-register.md`. The owner confirms hosted branch schemas match; that claim was not independently checked in this task. The BRD Section 35 identifies established direction: verified submission, screening before acceptance, prompt ticket creation, accountable routing, planning, reminders, escalation and leadership dashboards. Section 34 sign-off remains pending. The inventory contains 16 BO, 208 FR, 30 BR, 15 BQR, 35 UC and 25 UAT scenarios. PoC directions for all 25 decision topics are recorded in `docs/requirements/open-decisions.md`; exact resolution SLA targets are deferred, Telugu/English and web/mobile are approved PoC scope, and hierarchy/reference-data completeness remains unverified. No new Aadhaar requirement, clinical advice, emergency replacement, procurement or payroll scope. Database defaults do not establish government policy.

| FR range | Module / evidence |
|---|---|
| 001–008 | identity; verify, citizen-only access |
| 009–028 | intake; text/voice, attachments, clarification, review, validation |
| 029–045 | grievances; structured interpretation, original complaint, idempotent registration |
| 046–062 | assignment; role/jurisdiction eligibility, alternate, priority |
| 063–089 | case_management; plans, activities, proactive follow-up |
| 090–102 | field_operations; inspections and approved work orders |
| 103–122 | sla, escalation; policy, deadlines, history, escalation without loss of ownership |
| 123–132 | coordination; one citizen reference, lead/supporting departments |
| 133–153 | grievances, resolution; state machine, closure, reopening |
| 154–161 | communications; approved notifications and visibility |
| 162–171 | ai; bounded recommendations, corrections, reasons, no invented evidence |
| 172–185 | analytics; scoped reporting, common KPI definitions |
| 186–197 | administration; approved versioned policies |
| 198–208 | authorization, audit; restricted data, retention, override history |

Key differentiators: intelligent case management and multi-department coordination, not chat. FR-039–045 require prompt registration after screening; no AI classification/planning chain should block acknowledgement after acceptance. FR-167–171 distinguish recommendation and authorized decision. BR-021 prohibits closure with mandatory work outstanding; authorized exemptions must be recorded and governed. FR-199–202 demand scoped access. BQR-02/03/05/09/11/14 require availability, assisted voice, speed, accessibility, contingencies and approved compliance. All 25 UAT scenarios remain candidates and have not been executed; `uat-traceability.csv` retains their candidate mappings. Fixed-SLA warning/breach portions are deferred with fixed resolution targets; the separate five-working-day escalation direction remains in PoC scope.

### Business blockers and owners

| BRD decisions | Approval owner | Blocks |
|---|---|---|
| D-01–D-04 identity, languages, channels, assistance | PoC direction recorded by project owner | OTP provider pending; assisted submission deferred |
| D-05–D-07 eligibility, sensitivity, duplicates | PoC direction recorded by project owner | authorized screening criteria, detailed safeguards and duplicate matching details |
| D-08–D-10 hierarchy, officer responsibility, priority | PoC direction recorded by project owner | inspect existing data; validate completeness and priority rules |
| D-11–D-12 SLA targets and calendar | PoC direction recorded by project owner | fixed resolution SLA targets deferred; working-day exclusions approved; holiday source/timezone pending |
| D-13–D-15 plan review, reminders and escalation | PoC direction recorded by project owner | approval roles, reminder schedule and escalation edge cases |
| D-16–D-17 coordination and work orders | PoC direction recorded by project owner | responsibility data and authorization permissions |
| D-18–D-21 evidence, closure, reopening and availability | PoC direction recorded by project owner | evidence rules, reopening limits and availability completeness |
| D-22–D-23 privacy/retention and reporting | PoC direction recorded by project owner | detailed privacy/retention policy deferred; role/KPI details pending |
| D-24–D-25 acceptance and existing-system integration | deliberately deferred to project owner after testing/PoC | acceptance thresholds and replace/complement/integrate decision |

Keep a decision register with ID, owner, options, effective date, evidence, status. Synthetic fixtures explicitly labelled DEMO may unblock foundation testing, never be treated as approved policy. Resolve the tension between immediate acceptance and eventual assignment with an approved accountable intake/coordination queue. Clarify handling of mandatory priority before classification; do not invent a default severity. The BRD lists 126 PR positions, not verified staff.

## 2. Architecture decisions and trade-offs

Keep three repos if DB lifecycle/permissions genuinely require separation. Use one modular Python backend deployed as API + worker + scheduler (same release image), one Expo TypeScript UI, one Liquibase migration artifact. No separate microservices, Kubernetes, agent swarm, vector database, event streaming platform or fourth docs repo initially. A monorepo would simplify atomic changes and AI context, and is a credible alternative for a small team; three repos require pinned compatibility and coordinated release manifests. Reassess if cross-repo coordination repeatedly blocks delivery; splitting by bounded domain is preferable to splitting by agent.

| Layer | Recommendation | Alternatives / trade-off |
|---|---|---|
| Python | 3.12 or compatible supported release, uv + lockfile | Poetry/pip; validate all deps and support lifecycle before pinning |
| HTTP | FastAPI, Pydantic v2, OpenAPI | Django/DRF stronger batteries but less direct typed AI integration; Node/Nest adds language split |
| Persistence | SQLAlchemy 2 + psycopg; explicit transactions, repository ports | SQLModel or direct SQL; ORM not schema authority; no Alembic parallel migrations |
| AI orchestration | LangGraph StateGraph, bounded workflow nodes | direct functions for simple extraction; Temporal if durable business process complexity later warrants; ADK/other graphs possible behind adapter |
| Provider | model/speech ports; structured output validation; provider bake-off | direct vendor SDK faster initially but lock-in; abstraction must retain model-specific controls |
| Jobs | PostgreSQL-backed durable jobs + outbox; separate workers, leased jobs | managed queue + workers when throughput needs it; Celery+Redis adds broker; Temporal for complex orchestration |
| DB | existing PostgreSQL major initially, Liquibase Community-compatible SQL changesets | Flyway SQL simpler; Alembic Python-integrated but conflicts with DB repo ownership; validate edition features |
| UI | Expo Router, React Native + React Native Web, TypeScript | Flutter good native uniformity; separate Next.js dashboard may improve dense desktop accessibility; PWA cannot meet native distribution alone |
| UI data | TanStack Query, React Hook Form + Zod, minimal Zustand if needed, i18next | Redux Toolkit for complex client state only; avoid duplicating server state |
| Auth | approved OIDC provider, OTP integration, officer MFA | self-managed Keycloak for sovereignty but extra operational work; no bespoke password/OTP service |
| Files | approved object storage, signed short-lived URLs, malware quarantine | DB BLOBs complicate backups; no public URLs |
| IaC | Terraform/OpenTofu subject to licensing and org policy | cloud-specific templates simpler but less portable |
| CI | GitHub Actions, protected branches/environments | other enterprise CI if government policy; pin actions and use OIDC workload identity |
| telemetry | OpenTelemetry plus approved backend; optional self-hosted AI tracing | managed trace vendor only after data review |

Pin supported versions and hashes in foundation PR, after compatibility spikes; no exact dependency versions or cloud vendor assumed approved. Cloud selection: evaluate NIC/MeghRaj or an approved government-eligible provider, then an India-region deployment if authorized; example managed container, Postgres, object storage, secrets and messaging services. Confirm hosting, classification, procurement, model processing/retention, support access, backup location and transfer rules with authorities before any real data. No claim that a specific cloud or model is approved.

## 3. System and component diagrams

```mermaid
flowchart TD
  C[Citizen / officer / supervisor / leadership] --> UI[Expo web and native clients]
  UI --> EDGE[HTTPS gateway / WAF]
  EDGE --> API[FastAPI modular backend]
  IDP[Approved OIDC and OTP] --> API
  UI --> IDP
  API --> DOMAIN[Authorization and deterministic domain services]
  DOMAIN --> PG[(PostgreSQL: business + audit + outbox)]
  DOMAIN --> OBJ[(Private object storage)]
  PG --> WORK[Worker and scheduler]
  WORK --> GRAPH[Bounded LangGraph workflows]
  GRAPH --> MODEL[Approved model / speech adapters]
  GRAPH --> DOMAIN
  WORK --> MSG[Approved notification adapters]
  WORK --> PG
  API --> OBS[Redacted telemetry]
  WORK --> OBS
  DB[GRP_DB migration job] --> PG
```

```mermaid
flowchart LR
  API[API routers and DTOs] --> APP[Use cases and transaction boundaries]
  APP --> DOM[Domain rules and state transitions]
  APP --> PORTS[Repository and service ports]
  GRAPH[Graphs and typed node outputs] --> APP
  PORTS --> INFRA[SQL / storage / identity / messaging adapters]
  INFRA --> DB[(Postgres)]
```

Dependency direction: interface → application → domain; infrastructure implements ports. Domain must not import LangGraph, FastAPI, provider SDK, ORM, or UI contracts. Application layer owns authorization, transaction and idempotency. Graphs never call raw SQL or directly send citizen notifications. Analytics uses scoped query layer and approved views; dashboard totals are computed, not hallucinated by a model. No frontend DB credentials. A single source release may run distinct least-privilege service identities.

## 4. Repository organization and ownership

`GRP_AIENGINE` is canonical for cross-repo docs, requirements IDs, domain glossary, engineering policy, OpenAPI, events, release manifests, local integration compose and infrastructure; PO owns business source, architecture lead owns ADRs, platform owner owns infra, backend owner owns API. `GRP_UI` owns UX/accessibility, design tokens, client workflows and tests. `GRP_DB` owns database migrations and schema contracts, role/grant policies and recovery. Shared copies are generated, pinned and checksum-checked; never hand-edit a mirror. Each repo retains own local conventions and ADRs only for local decisions. A cross-repo decision belongs in canonical architecture ADRs. A fourth repo is deferred until separate platform ownership or compliance requires it.

### GRP_AIENGINE (target tree)

```
AGENTS.md / CLAUDE.md / README.md / Makefile / pyproject.toml / uv.lock
.github/{copilot-instructions.md,pull_request_template.md,CODEOWNERS,workflows/}
.claude/{settings.json,commands/,agents/}
docs/{architecture.md,glossary.md,conventions.md,security.md,engineering-playbook.md}
docs/{requirements/,adr/,specs/,runbooks/,decisions/,templates/}
contracts/{openapi.json,events/,examples/}
releases/                       # immutable compatible release manifests
src/grp/{api/,application/,domain/,infrastructure/,settings/}
src/grp/domain/{identity,intake,grievances,assignment,case_management,field_operations,sla,escalation,coordination,resolution,communications,analytics,administration,authorization,audit}/
src/grp/ai/{graphs/,nodes/,state/,tools/,providers/,schemas/,policies/}
src/grp/{workers/,scheduler/}
prompts/{intake/,routing/,planning/,summarization/,communication/}
evals/{datasets/,rubrics/,baselines/,runner/}
tests/{unit/,integration/,contract/,workflow/,security/,e2e/}
infra/{modules/,environments/}
local/{compose.yaml,env.example}
scripts/{sync-context,export-contract,verify,bootstrap}/
```

### GRP_UI (target tree)

```
AGENTS.md / CLAUDE.md / README.md / package.json / pnpm-lock.yaml
.github/{copilot-instructions.md,pull_request_template.md,CODEOWNERS,workflows/}
.claude/{settings.json,commands/,agents/}
docs/{architecture.md,glossary.md,conventions.md,security.md,adr/,specs/,runbooks/,design/,shared/}
src/app/{(public)/,(citizen)/,(officer)/,(supervisor)/,(leadership)/,(admin)/}
src/features/{intake,grievances,work_queue,case_plan,inspections,work_orders,dashboards,admin}/
src/{components/,design-system/,i18n/,hooks/,state/,auth/,platform/,utils/}
src/api/{generated/,client/}
assets/ / stories/ / tests/{unit,component,visual,e2e,accessibility}/
scripts/ / app.config.ts / eas.json
```

### GRP_DB (target tree)

```
AGENTS.md / CLAUDE.md / README.md / Makefile
.github/{copilot-instructions.md,pull_request_template.md,CODEOWNERS,workflows/}
.claude/{settings.json,commands/,agents/}
docs/{architecture.md,glossary.md,conventions.md,security.md,adr/,specs/,runbooks/,shared/}
legacy/schema-original.sql       # immutable supplied dump, restricted if sensitive
changelog/db.changelog.yaml
changelog/changes/{000-baseline/,001-identity/,002-case-management/,003-sla/}
config/{liquibase.properties.example,roles/}
seeds/{reference/,demo/,synthetic/}
schema/{snapshot.sql,data-dictionary.md,erd.mmd}
tests/{migration/,constraints/,permissions/,fixtures/,drift/}
scripts/{validate,bootstrap,export-schema,verify}/
```

Standing context: AGENTS is concise operational entry point; README setup; architecture module boundaries; glossary domain terms; conventions formatting/naming; security data and permission rules; ADR why; runbooks recover/operate. Intent: docs/specs/GRP-xxx/{spec,plan,tasks}.md; source requirement IDs, approval and scope. Verification: tests, evals, quality gates and PR template. CODEOWNERS human reviewers. prompts are runtime assets distinct from coding-agent instructions. `.claude/commands`, `.claude/agents`, `.github` adapters invoke shared workflows; no conflicting rules. `docs/shared` generated from a pinned canonical revision. Use `AGENTS.md` as local canonical entry point, `CLAUDE.md` imports it, Copilot adapter explicitly points to it or generated content verified by CI. Tool instruction support varies; validate installed harness. Do not trust instruction files as permission enforcement.

## 5. Specification-driven engineering playbook

Context → specify → plan → tests/evals first → build small slices → verify → review → commit/PR → learn. Human PO owns why/acceptance, architect owns boundaries/ADR, domain owner approves policy, security/data owner approves sensitive changes, engineer owns proof. AI may draft specs, propose plans, implement, review and summarize; AI review is not human approval. Read approved spec and relevant ADRs; raise gaps as blockers or explicitly scoped assumptions. Never invent rules. If contradictory requirements, stop impacted slice and record decision. Use worktree per task, small diff and separate reviewer. Do not blindly accept generated code or tests; independently inspect negative scenarios, expected outputs and actual logs. Do not modify tests simply to make a regression pass.

| Tier | Required intent and approval | Verification / review |
|---|---|---|
| 1 low risk | issue + acceptance bullets + risk check; no full spec | targeted tests, lint/typecheck, applicable CI; one human reviewer |
| 2 story | spec/plan/tasks, PO and lead approve significant design before build | unit/integration/contract/UI tests as relevant; regression, reviewer + feature owner acceptance |
| 3 auth, data, prompt/model, graph, API/DB, major architecture | spec/plan/tasks + threat/impact, ADR when decision, domain/architecture/security/DB approval as relevant before coding | full applicable gates, adversarial eval, migration/compatibility, staging/UAT, rollback, independent code owner approval, production environment approval |

Any policy, permissions, prompt/model, schema or contract change is Tier 3 even if one line. Escalate tier if scope changes. No approval bypass on urgent fixes; incident procedure can define expedited review with evidence.

Definition of Ready: approved intent and numbered AC; relevant BA decisions resolved or explicitly mocked in non-production; owner, tier, boundaries, dependencies, test/eval oracle, impact/rollback, approved plan as required. Definition of Done: AC linked to passing evidence, required gates pass, security/privacy reviewed, versioned docs/contract/migrations/prompts updated, deployment/rollback demonstrated where applicable, review approved, no unresolved critical issues, and tasks reflect actual state. A merge is not production acceptance.

Reusable commands (logical names, adapters not vendor-specific): `/context` read pinned docs and report constraints; `/specify` draft requirements/questions; `/plan` design/risks; `/test-first` write test/eval cases; `/implement-task` approved small slice; `/verify` run real checks with output; `/review` inspect risk; `/handoff` update tasks and report blockers; `/learn` propose durable test/rule/ADR. Specialized roles: spec analyst read-only; architect read-only; implementation agent workspace-only; test/eval engineer sandbox; migration reviewer dry-run nonprod; security reviewer read-only; release agent prepares manifest only. Canonical workflow descriptions under docs/engineering-playbook or docs/workflows; thin tool adapters. Session handoff records branch, spec/plan revision, task IDs, files, commands/exits, remaining risks. Recurring correction → test/lint/policy first, ADR for architectural change, concise instruction when automation impossible. Human reviews instruction changes too.

## 6. LangGraph architecture (runtime, not coding agents)

Use graphs as bounded AI workflows; do not equate eight BRD assistance capabilities with eight independent agents. Recommend intake graph, routing enrichment graph, plan graph, and optional summarization/communication graph; monitoring and escalation are deterministic scheduled services. A graph starts and ends around a single decision task; business state lives in PostgreSQL tables, not a graph's memory. No indefinitely running supervisor agent.

```mermaid
flowchart TD
  START([Verified submission draft]) --> N[Normalize / transcribe]
  N --> E[Extract facts and candidate classifications]
  E --> V[Validate structured output and approved policy]
  V -->|missing| Q[Clarification interrupt]
  Q --> E
  V -->|uncertain / sensitive| H[Authorized review interrupt]
  H --> V
  V -->|confirmed ineligible under policy| R[Record reason / review path]
  V -->|accepted| REG[Domain transaction registers and outboxes]
  REG --> ACK[Return ticket number]
  REG --> J[Durable post-acceptance job]
  J --> ROUTE[Recommend routing from approved catalogue]
  ROUTE --> ELIG[Domain checks eligible owner or review queue]
  ELIG --> PLAN[Draft case plan from approved templates]
  PLAN --> AP[Officer review / approval]
  AP --> TASK[Domain activates approved activities]
```

Separate immediate danger path at ingestion and after extraction: approved urgent guidance and notification/referral without waiting for nonessential questions, never replaces emergency services; sensitive cases routed to restricted review, not normal work queue. No auto rejection based solely on LLM inference, criticism, emotional language, allegation of illegality or absent photo. Distinguish pre-registration decision from registered REJECTED state. Low confidence and conflicting data abstain. Duplicate candidate search via normalized geographic/category/time keys + pg_trgm, possible embeddings only after approved privacy and demonstrated need; link not merge automatically. Citizen confirms/corrects extracted facts; after approved minimum acceptance, transaction unique ticket plus outbox, no wait for plan. If model unavailable, save draft and allow approved manual screening/registration and later enrichment. Do not promise ticket until commit.

Graph state typed (TypedDict or Pydantic at boundaries): workflow_id, thread_id, graph_version, submission_id/ticket_id, authorized principal/scope reference, policy version, language, redacted transcript reference, extracted facts with provenance, candidate IDs, uncertainty flags, review state, attempt count, errors. Do not store secrets, bearer tokens, raw voice or unnecessary medical/student data in checkpoints. `ai_runs` records model ID/provider, config/prompt hash, input/output reference, rubric version, token counts, latency, decision/reason/override. Structured output includes candidate IDs, evidence references, missing fields and abstain reason; never fabricated approvals or officer names. Tool calls use allowlisted typed queries and domain commands, no SQL, shell, arbitrary HTTP, or unrestricted case lookup. Actor and scope derived server-side; reauthorize on every tool/resume; model output never grants permission. Recommendation provenance references approved catalogue/policy versions, not hidden chain-of-thought.

Use durable PostgreSQL checkpointer in separate schema with migrations managed by GRP_DB (review version-specific setup SQL, no runtime auto-DDL). Checkpoint IDs distinct from business case IDs; one logical run per thread, serialize resume, record graph version. A review record is created transactionally before interrupt; authenticated reviewer submits decision with reason/version; resume job rechecks permission and stale policy/record; terminal resolution audited. Interrupt/retry may re-execute nodes: all effects via idempotent domain commands; persist stable business key before effect, no reliance on checkpoint alone. Version graphs and state schema; drain old runs or use tested compatibility/migration before deployment. Keep bounded attempts, timeout budgets, backoff/jitter for transient errors, do not retry invalid/auth failures, dead-letter or manual review after limit. Per-graph model/token/time limits, quotas per user and provider, circuit breaker, smaller model for routine extraction after evaluation; parallel independent read-only nodes only when justified. Cache approved static policy context keyed by version, never cross-user private responses. Model fallback requires equivalent privacy and evaluation approval.

### Business monitoring without LLM loops

Scheduler claims due jobs using leases and `FOR UPDATE SKIP LOCKED`; transaction records outbox and next due date, workers retry with stable effect key. Deadline stored in UTC; the SLA service applies only a government-approved calendar and timezone. D-11/D-12 remain pending; no calendar or target is established by this proposal. Recalculate only under approved events, preserve original commitment and policy version. Escalation trigger/level/episode unique, no duplicate reminders, no implicit owner transfer. Notification provider delivery may be at least once; use provider idempotency when available, otherwise reconcile and record unknown outcome. Case-risk flags use due dates, dependencies, blocked activities and approved thresholds. Model optionally drafts summary from scoped case data, never calculates authoritative deadlines. On crash between DB and send, reconciliation prevents silent loss; monitor lag, expired leases, dead letters, stale unassigned cases. Avoid unbounded retries for urgent cases; manual alert path.

## 7. Database design and migration strategy

Supplied dump: 20 tables, 3 views, 29 FKs, no RLS DDL. `emp_dept_map` PK user_id alone prohibits multiple departments; role and jurisdiction not scoped together. `users` mandates email/password_hash/address fields; mobile-only OTP integration requires reconsideration. `ticket_comments` default PUBLIC; `tickets` single department, no participant model, nonnull priority; no dedicated validation or case plan tables; `ticket_assignments` lacks reason; `routing_rules.sla_hours` mixes routing and SLA; nullable FKs and cascade deletion on ticket history/attachments/assignments/visits/work orders, no explicit RLS. Most timestamps naive. `vw_assignee_workload` ignores On Hold, `vw_ticket_sla` requires rejected/reopened policy semantics, multi-dept joins can double-count. `ai_extractions` has model/prompt/json but no ticket link or graph/eval provenance. Evidence photo URL and work order status alone not sufficient authorization. Existing database data, grants, deployment and migration history unknown.

Proposed logical ERD (names are not approved DDL):

```mermaid
erDiagram
  CITIZEN ||--o{ SUBMISSION : makes
  SUBMISSION ||--o{ VALIDATION_DECISION : receives
  SUBMISSION ||--o| TICKET : accepted_as
  TICKET ||--o{ CASE_DEPARTMENT : includes
  DEPARTMENT ||--o{ CASE_DEPARTMENT : participates
  OFFICER ||--o{ OFFICER_RESPONSIBILITY : holds
  TICKET ||--o{ ASSIGNMENT : history
  TICKET ||--o{ CASE_PLAN : versions
  CASE_PLAN ||--o{ ACTIVITY : contains
  ACTIVITY ||--o{ ACTIVITY_DEPENDENCY : depends_on
  TICKET ||--o{ SLA_COMMITMENT : history
  TICKET ||--o{ ESCALATION_EVENT : triggers
  TICKET ||--o{ STATUS_HISTORY : records
  TICKET ||--o{ RESOLUTION : versions
  TICKET ||--o{ EVIDENCE : supports
  TICKET ||--o{ AI_RUN : informs
  TICKET ||--o{ NOTIFICATION : communicates
```

Retain existing `tickets` as canonical case record; case_department role lead/support with one lead enforced by partial unique index and application transaction; allow unresolved lead in accepted-but-unassigned queue pending approved policy. `officer_responsibilities` scopes officer+role+department+jurisdiction+effective interval; separate geographic tree from organizational reporting and institutions (schools/PHCs). Check cross-department scope by explicit participation and sensitivity, not broad role union. `case_plans` versioned draft/approved; `activities` owner, target, mandatory flag, dependencies, status and documented blockers; avoid cycles. `sla_policies`, `sla_commitments`, `sla_extensions`, `escalation_events`, `notification_deliveries`, `outbox`, `jobs`, `review_requests`, `validation_decisions`, `idempotency_keys`, `resolutions`, `feedback`, `ticket_links`, `audit_events`, `policy_versions`, `ai_runs` augment schema. One unique accepted submission mapping/idempotency key; payload hash rejects key reuse with different body. Use FK and check constraints for structural invariants, partial uniques for one active accountable owner and lead, optimistic version and transaction locks for transitions; explicit actor/time/reason. Reopening preserves prior history and increments count, moves active status per approved policy; do not add permanent Reopened status. Audit append-only permission, restricted export and separate retention/legal hold. Retention approved before production; no hard-delete application grant. Private evidence objects with checksum, classification, scan status, actor, retention. Use `timestamptz`, legacy timestamp conversion only after timezone evidence; store UTC. SQL views for approved KPI; no model math. Consider RLS defense-in-depth with transaction-local trusted scope and non-owner app role, FORCE RLS where needed, test connection pooling reset and privileged bypass. Service identities separate migration owner, app, worker, analytics, audit, backup. Never trust client-provided scope.

### Liquibase adoption

1. Archive exact source bytes/checksum, decode UTF-16 to UTF-8 working copy; dump includes psql `\\restrict`/`\\unrestrict` and session SETs, not a portable Liquibase changeset. Extract/review schema, extensions, constraints, views and privileges; no destructive default. Restore into disposable PostgreSQL using compatible pg client after inspection (not done here).
2. Create deterministic ordered baseline changesets with separate schema/extension setup requiring authorized role; verify clean DB equals reference for intended objects. New DB applies baseline normally. Existing DB must be fingerprinted against baseline (including grants and drift); only after review use changelog-sync for exactly verified baseline, never for unverified future changes. Back up first.
3. Root YAML includes explicit version directories; formatted SQL changeset identifiers `grp:<issue>-<sequence>` e.g. `grp:GRP-042-001`, file `20261129-GRP-042-add-case-departments.sql`; immutable once applied, no editing checksums. Review SQL and rollback or documented irreversible forward-fix. Reference approved FR/ADR.
4. CI on empty and previous supported schema, validate, preview update SQL, upgrade populated synthetic data, assert schema/constraints/grants/RLS, check application N and N-1 compatibility, test rollback only where safe; verify repeat update is no-op and drift compare with migrated reference. Drift excludes documented managed system objects only. Do not auto-apply generated diffs.
5. Expand → backfill in bounded batches → validate/dual-read or write → switch → contract after old clients/workers drained and rollback window closed. Lock timeout and index strategy; nontransactional DDL separate when needed. Migrate via single controlled CI job not each API replica; app has no DDL privileges. Production destructive changes require independent DBA approval and verified recovery.
6. Seeds: versioned reference approved departments/categories/policies, separate synthetic/demo fixtures never production, no real citizen data in Git. Version and approve business policy changes at runtime through admin workflow, not raw DML; migration seed provenance recorded.
7. Encrypted backups/PITR, separate approved region/account or zone as policy permits, restore drill including attachments and checkpoint compatibility; propose RPO 15 min/RTO 4 h pending business signoff. Use forward fix for unsafe rollback; coordinate rollback app and compatible DB, do not blindly reverse migrations after writes.

## 8. Cross-platform frontend

One Expo Router app initially, feature modules share business DTOs, query hooks, form validation, i18n, design tokens and primitives. Responsive layouts: citizen wizard on small screens, officer work queue split list/detail and dense accessible tables on web; leadership charts with textual alternatives. Platform-specific files `.web.tsx`/`.native.tsx` for desktop tables, audio, maps, auth callbacks and downloads. Design spike tests Telugu rendering, voice recording/permission and uploads across browser/iOS/Android, screen readers, keyboard/focus, contrast, large font, low-bandwidth resumable uploads and retry UX. Target WCAG 2.2 AA as engineering proposal plus approved government accessibility standards. If desktop grids or accessibility fail, separate React web app inside same repo while retaining shared packages/API; don't chase arbitrary reuse %. Design docs include tokens, spacing, typography, component states, mobile/desktop examples, screen flows, interaction rules, error/empty/loading/permission states, approved copy in both languages; Storybook or equivalent and screenshot tests.

Routes: public/auth; citizen submit/clarify/history/detail/feedback; officer queue/plan/task/inspection/workorder; supervisor approvals/escalations; leadership reporting; authorized admin policy editing. Route guards improve UX only; server authoritative. Use TanStack Query with scoped keys and clear cache on logout/role switch; no private persistence by default. Native OIDC authorization code with PKCE via system browser, short-lived token and secure storage for refresh token if approved; web same-origin BFF/session cookie HttpOnly Secure SameSite with CSRF protection; never localStorage tokens. Device lock/logout and revocation. No unrestricted offline citizen data; encrypted minimal draft cache only after approval. Upload quarantine, permission denial and retry states, no public links. Web static build or BFF gateway; native signed builds, store/internal distribution approval, platform secrets isolated, OTA updates only compatible and approved. Generated TS types/client from exported OpenAPI, wrapper handles auth, pagination, errors and retry/idempotency. UI must not recompute routing/SLA policy or grant access. Use Jest + RN Testing Library, Playwright web, Maestro or Detox native (choose after spike), visual/axe checks and human assistive tech test. Real devices/low bandwidth tests before pilot.

## 9. Cross-repo contracts and release workflow

Feature `GRP-042` has one canonical spec/plan/tasks in AIENGINE; UI/DB reference exact approved commit and own local task evidence. Canonical shared context released as versioned archive with checksum, copied under docs/shared by sync script; CI fails stale/unapproved version relative to manifest, not merely latest main. Export deterministic OpenAPI and event schemas, run breaking change diff, publish artifact immutable with version and SHA. UI regenerates client and CI checks no manual changes. DB publishes migration bundle and schema compatibility version; backend declares supported DB range, UI declares API contract range. API `/api/v1` additive evolution, removal only after mobile adoption window, deprecation and approval. Event payload versions and idempotency keys; no direct cross-repo imports. Example proposed `release-manifest.yaml` pins three Git SHAs, image digest, OpenAPI digest, DB baseline, prompt/eval hashes, deployment compatibility and approval evidence; values placeholder until release.

Sequence: approve feature spec, linked DB expand PR, backend compatible PR/contract release, generated UI client PR; integration tests with pinned candidate SHAs (including previous UI/API and schema). Merge dependency order, stage exact manifest; deploy DB expand, backend API+workers (drain or compatible graph state), UI web/native, verify smoke/metrics/UAT, contract cleanup later. On failure stop promotion; roll app back only if schema and graph states compatible. Use release manifest artifact rather than arbitrary latest checkout. Cross-repo changes are not atomic; use feature flags default off and compatibility windows. No secrets in manifests; signed provenance and immutable artifacts. AI agents receive sibling checkouts read-only by default, edit only designated repo/worktree; orchestrating human reviews each PR. One owner for canonical source.

Local workspace: sibling repos under `grp-workspace/`; canonical script checks pinned refs, `docker compose` starts PostgreSQL, migration job, object storage emulator, mail/SMS fake, identity emulator/test IdP, API, worker/scheduler; Expo dev server separately. Use `.env.example` placeholders, ignored local env, synthetic data, deterministic mock model by default; real approved sandbox provider opt-in. Proposed commands: `make bootstrap`, `make up`, `make migrate`, `make seed-demo`, `make verify`, `make e2e`, `make down` (no volume deletion default); DB reset separate explicit local guard. Native simulator/emulator or development build; never share production credentials. Commands are interface proposals, not yet executable.

## 10. Verification and AI evaluations

Unit: state transitions, jurisdiction, eligibility, SLA calendars/transfer/reopen, dependency rules; property/concurrency tests for idempotency, double closure and worker claims. Integration: real disposable PostgreSQL, auth middleware, grants/RLS, transactional outbox, provider fake, object scan and retries, graph checkpoint/interrupt/resume and version upgrade. Contract: generated API client, breaking diff, consumer fixtures, webhook signature/event version. E2E: BRD UAT-01–25 including native voice and three-dept case, cross-role and audit. Migration: empty, previous version + populated fixtures, repeat, permissions, drift/restore. Frontend: component, visual, accessibility, browser/native. Load: queue bursts, database locks, dashboards, provider downtime, failover; test scoped data and latency under agreed pilot workload.

AI eval distinct from tests. Version dataset JSONL, rubric, prompt templates, provider/model config and baseline with code; held-out cases separate from development, no real citizen data without approval. Seed proposal 300 human-reviewed synthetic examples, stratified across 3 departments, Telugu/English/code-switch, voice transcription noise, sparse/ambiguous inputs, multi-dept, critical, sensitive, lawful allegations, adversarial injections, duplicates and false matches. Include independent critical safety slice (at least 60) and negative privacy/authorization suite; sample sizes and confidence intervals reported, not claims of absolute safety. Expand with consented/deidentified approved pilot incidents. Dual BA/domain labels and adjudication; bilingual reviewer for Telugu, avoid judge-only scoring. Evaluate exact ID/field precision/recall, policy-groundedness, task relevance, evidence provenance, abstain calibration and latency/cost. Compare candidate and baseline on same held-out inputs, repeated runs on stochastic tasks, version model snapshot where possible, record run configuration and actual counts. No auto deployment if dataset insufficient; route uncertain high-risk outputs to human.

| Proposed engineering release gate | Measurement |
|---|---|
| Structured schema valid ≥99% raw; 100% after gate | valid / attempts; invalid output cannot enter domain |
| Single-dept routing ≥95% reviewed automatically routed, ≥80% coverage on eligible clear cases | accuracy and coverage by department/language; no hiding abstentions |
| Multi-dept lead/support exact-set ≥90% | approved scenarios; pending policy excluded and counted |
| Critical/sensitive review recall 100% on curated release suite | zero missed in that suite; no guarantee of real-world perfection |
| Genuine complaint false rejection ≤1%; zero on sensitive/legal-allegation suite | human labels; no model-only rejection |
| Grounded critical facts/approvals 100%; overall ≥95% | human evidence rubric, unsupported claims fail |
| Case plan actionable and policy-grounded ≥90% | reviewer score ≥3/4, mandatory constraints pass |
| Unauthorized access/action, duplicate ticket, fabricated approval | zero observed in release suite; any failure blocks |
| Performance proposal | p95 core non-AI API ≤500ms at agreed pilot load; accepted ticket commit/ack ≤2s after acceptance; AI intake p95 ≤15s text excluding review; voice separate benchmark |
| Cost proposal | approved INR/run budget before pilot; no >10% regression vs approved baseline without exception |
| Regression | no critical regressions; no >2 percentage-point drop on key metrics or slice below floor without explicit approved exception for noncritical gates |

Thresholds are proposed technical gates, not BRD KPI targets. BRD p33 illustrative business targets: 90% correct routing, 95% accountable ownership, 85% SLA compliance, 100% critical notification, 90% evidence compliance, 80% citizen satisfaction; BA approval pending. Measure production KPI cohorts and exclusions separately. CI runs deterministic tests and small eval smoke on PR; full held-out eval on prompt/model/graph changes and release, scheduled drift checks. Keep provider keys out of untrusted PRs; protected evaluation runner uses sanitized fixtures. Human evaluates failures and signs off; no suppressing failed tests or moving held-out cases into training without versioned protocol. Store redacted evidence and artifact hashes.

## 11. Security, governance and DevOps

Threat model: IDOR/cross-jurisdiction and cross-dept leaks; restricted child/health data; prompt injection from text/voice/documents; OTP abuse, impersonation; malicious uploads; notification data leak; model vendor retention; unauthorized closure/approval; tampered audit; supply-chain agent exfiltration. Controls: OIDC verified issuer/audience/expiry, server authorization RBAC+relationship/jurisdiction+sensitivity policy, officer MFA and revocation, rate limit OTP and retries, secure cookies/PKCE, encryption transit/rest, private subnets, least privilege, scoped presigned downloads, scan uploads and restrict size/type, no model direct write, no untrusted content as instructions, egress allowlist, output validation, human approval with reason and case version, audit security events, monitor deny anomalies. Record safe rationale and evidence refs; never log raw OTP, credentials, medical/student details, full prompt or raw citizen data by default. Restricted encrypted audit artifacts when necessary, approved retention/deletion and legal hold. Separate citizen-visible DTO from internal DTO. Emergency and safeguarding paths require approved localized instructions and restricted review; no medical diagnosis or expenditure decision. Privacy impact assessment, legal review of applicable India DPDP Act/rules, CERT-In directions and GIGW/approved accessibility requirements, procurement/security classification, vendor data handling, residency/retention, incident reporting and independent security audit before production. No compliance certification implied.

CI guardrails: pre-commit format/lint (Ruff, ESLint/Prettier), mypy/pyright, tsc, pytest, dependency audit/pip-audit/npm audit or approved scanner, secret detection (Gitleaks), SAST (CodeQL/Semgrep as approved), SBOM and image scan, IaC policy check, API diff, DB migration/drift and permission tests, eval gate; enforce status checks, branch protection, CODEOWNERS, no direct pushes, required independent review, signed artifacts, least privilege Actions tokens, pin third-party actions to reviewed SHA. Production protected environment approval and short-lived workload identity. Agents restricted to workspace/sandbox, no production secrets, no destructive commands or auto deployment, no internet exfiltration, no auto-approval. `.claude/settings` is convenience, enforce sandbox/network/CI separately. Separate infra and release roles. Agent-generated files untrusted until reviewed.

Environments: local mocks, shared dev synthetic, isolated CI ephemeral, staging production-like sanitized, production isolated account/project. Managed container API behind gateway/WAF; worker private, singleton scheduler via lease, managed PostgreSQL HA/PITR, private object storage, managed secrets, outbound messaging/model adapters approved; no Kubernetes initially. Example cloud mappings evaluated after policy: NIC/approved provider container service or VM, managed Postgres, object store, key vault and monitoring; AWS ECS/RDS/S3, Azure Container Apps/Postgres/Blob or GCP Cloud Run/Cloud SQL/Storage only if specific offering approved. Terraform plans reviewed and environment state encrypted. Deployment: build once, test/sign SBOM, promote digests, migration job, rolling/canary compatible backend, UI deploy, smoke, human go/no-go. Native release slower; backward compatibility mandatory. Rollback playbook with graph drain and schema compatibility, forward fix if data changed. Alert on job lag, missed reminders, dead letters, critical case unassigned, auth anomalies, DB saturation, provider errors, cost spike and SLA risk; trace correlation ID across ticket/request/job/graph/outbox, restrict trace attributes, no sensitive payloads. Dashboards measure p50/p95, token/cost by model and graph, failure/abstain and review backlog, message delivery, uptime. Propose 99.9% monthly availability, RPO 15m/RTO 4h, confirm capacity and targets with sponsor. Incident playbook: triage, disable AI via feature flag, manual intake/review and notification fallback, restore, notify authorities per approved policy, postmortem test/runbook. Restore DB plus evidence and graph version in rehearsal, not assumed successful.

## 12. Phased roadmap (exit criteria, not calendar commitments)

| Phase | Work | Exit gate |
|---|---|---|
| 0 architecture review | business decision register, repo decision, stack spikes, schema inventory, threat model | sponsor/tech/BA agree proposed boundaries and tier rules; approve foundation only |
| 1 engineering foundation | repos, instructions/templates, CI, local compose, identity mock, baseline migration verified, contract pipeline, synthetic eval harness | empty and upgrade DB tests, no secrets, reproducible hello-world integration, approved ADRs |
| 2 citizen intake vertical slice (PR example) | verified text/voice, screen/clarify, unique registration, citizen history, assignment review | relevant D-01–10 approved; UAT-01–06, 10, 19, 21–22 as applicable; no cross-user leak; Telugu spike |
| 3 intelligent case management | plans, tasks, SLA, escalation, field inspection/workorder, reminders, resolution/reopen | UAT-11–18,25; policy approval and recovery tests; case ownership retained |
| 4 multi-department PoC | Education/Health catalogue and hierarchy, lead/support plans, coordination, sensitive review | UAT-07–09,23–24; three departments end-to-end; no premature closure |
| 5 governance and full PoC | scoped dashboards, audit, KPI definitions, notification channels approved, all UAT | all 25 UAT and approved Must scope evidenced; stakeholder sign-off, benchmark, defect disposition |
| 6 production pilot | privacy/security audit, hosting approval, DR restore, operational runbooks, on-call, native/web distribution, integration/cutover | approved data handling and readiness, restore/load evidence, human release approval; phased expansion by policy |

Phases 2–6 are future business implementation, not authorized now. No calendar estimates without team size, budget, procurement and policy schedule. Do not silently cut Must scope from PoC. Phase 0/1 can use synthetic data and nonbusiness scaffolding only after approval.

## 13. Primary external technical references (checked during preparation)

- LangGraph interrupts and replay/idempotency: https://github.com/langchain-ai/docs/blob/main/src/oss/langgraph/interrupts.mdx and https://github.com/langchain-ai/docs/blob/main/src/oss/langgraph/fault-tolerance.mdx
- Expo web and platform-specific modules: https://docs.expo.dev/workflow/web/ and https://docs.expo.dev/router/advanced/platform-specific-modules/
- Liquibase changelog and PostgreSQL support: https://docs.liquibase.com/community/user-guide-5-0/what-is-a-changelog and https://docs.liquibase.com/community/integration-guide-5-0/what-support-does-liquibase-have-for-postgresql
- Coding-agent instructions: https://code.visualstudio.com/docs/agents/reference/custom-instructions-reference
- Government cloud context: https://cem.nic.in/index.php/content/index/meghraj-cloud

These external references are background sources; they do not establish GRP compliance, selected versions, tested compatibility or cloud procurement eligibility. This architecture review package was prepared without live GitHub or production access. GRP-001 inspected the local clones and schema snapshot without executing it. The project owner has since confirmed the snapshot represents the existing PostgreSQL database. Deployed-schema compatibility and reference-data completeness remain unverified. No dependencies, migrations, business functionality, active CI or application runtime have been installed or initialized. Repository foundation artifacts are documentation and examples, not functioning application code. GRP-001 is complete; the next recommended application task is DEV-01 and requires separate human approval.
