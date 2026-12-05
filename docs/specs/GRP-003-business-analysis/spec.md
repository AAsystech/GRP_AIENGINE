# GRP-003 — Business analysis and prioritized development backlog

**Status:** Documentation task authorized; submitted for human review. No application implementation authorized.

## Purpose and source authority

Record the project-owner-approved PoC directions supplied in the GRP-003 authorization request, preserve the original draft BRD wording and priorities, and organize the existing capability-level backlog with traceability to source requirements and candidate UAT scenarios. The source BRD remains draft and authoritative for its original wording. The owner’s directions supplement it; they are not formal government policy approvals. No approval date, named authority, or separate decision evidence is inferred.

## Scope and deliverables

- Update `docs/requirements/open-decisions.md`, retaining all D-01–D-25 identifiers and original BRD questions and distinguishing approved PoC direction, pending implementation detail, deferred scope and pending policy/security approval.
- Create `docs/requirements/development-backlog.csv` with the 20 approved DEV capability IDs and requested traceability, ownership, scope, AI/deterministic boundaries, UAT links, acceptance criteria and readiness fields.
- Preserve all 208 FR source IDs and their original Must/Should priority. Identify explicit PoC deferrals without deleting or downgrading BRD scope.
- Create this spec, `plan.md`, `tasks.md` and `verification.md`.
- Synchronize only the existing canonical shared-context allowlist into GRP_UI and GRP_DB.
- Correct only stale current-status statements needed for approved PoC decisions, the existing database snapshot, completed GRP-001 and feature-branch workflow.

## Approved PoC directions

The decision register is canonical for all 25 directions and remaining detail. Principal behaviors: verified citizen OTP using an initially practical mobile or email provider; Telugu and English; web and mobile; no assisted or external-channel submission initially; genuine grievances accepted with screening and clarification; sensitive matters protected with authorized access and human review as needed; independent tickets and duplicate links with idempotent retries; existing database hierarchy and officer data; AI recommendations validated deterministically; no fixed resolution deadlines; working-day calculations exclude weekends, holidays and authorized On Hold; officer review before plan activation; daily reminders; escalation after five working days without turning it into an SLA; protected expenditure/work-order approvals; citizen confirmation before final closure; citizen-requested reopening with lifecycle history; authorized leadership pending dashboards; acceptance and existing-system integration decisions deferred to the owner.

## Backlog organization and sequence

The 20 rows in the CSV retain DEV-01 through DEV-20. DEV-01 is the recommended next, separately approved coding task. The first business workflow after it is citizen submission, validation/understanding, then prompt registration; assignment follows without delaying acknowledgement. Security, administration, communications and AI governance are cross-cutting. Dependencies indicate prerequisites, not a rigid serial plan. Existing BRD Must requirements remain traceable even where PoC scope is deferred.

## Runtime AI and deterministic boundaries

Use bounded LangGraph workflows within GRP_AIENGINE. Runtime workflows may understand Telugu/English submissions, extract facts, identify missing information/location/issue, summarize, recommend categories/duplicates/uncertainty, recommend routing/priority/lead/supporting departments/alternates, draft plans/activities/inspections/work orders/evidence, summarize progress/risks, assist evidence review and draft communications. Tools are allowlisted and database-backed; outputs retain provenance and uncertainty.

Deterministic application services own authentication/authorization, acceptance, registration/idempotency, officer eligibility, policy enforcement, reminders, working-day and five-day escalation calculations, state transitions, transactions, audit, citizen confirmation/reopening, dashboards and work-order approval enforcement. AI cannot invent departments, officers, approvals, completed work or evidence, and AI recommendations grant no permission.

## Existing database strategy

The project owner confirms `schema.sql` is a snapshot of the existing PostgreSQL database. It is an existing asset to preserve and evolve, not a greenfield replacement. GRP_DB owns schema and migration management; AIENGINE must not create or alter tables automatically. A future approved database task must inspect tables, views, constraints, relationships and references; compare actual database state with the snapshot; inspect migration history before any Liquibase baseline; identify gaps; preserve compatible objects/data; and apply only necessary reviewed incremental migrations. Existing defaults do not constitute policy. GRP-003 does not connect to, query or modify a live database, use credentials, execute schema SQL, create migrations or run changelog-sync. Deployed compatibility and reference-data completeness remain unverified.

## Exclusions and explicit deferrals

No application code or workflow implementation; no framework initialization or dependency installation; no database access/migration; no production provider selection; no formal government-policy claim; no real citizen data; no fixed resolution SLA; no assisted or WhatsApp/external submission; no detailed privacy/retention policy; no acceptance threshold or legacy-system integration decision; no CI/CD, branch-protection, commit, push or merge change. The original Must scope remains visible for later stakeholder reconciliation. Advanced reports may follow the initial pending dashboard.

## Acceptance criteria

- **AC-01:** Backlog maps all 208 unique FR identifiers.
- **AC-02:** All 25 decisions show PoC direction and remaining detail/status distinctly.
- **AC-03:** Applicable BO, BR, BQR and UC identifiers are traceable.
- **AC-04:** All 25 UAT scenarios are accounted for as candidates/not run.
- **AC-05:** Dependencies and development ordering are coherent and non-serial where appropriate.
- **AC-06:** Runtime AI and deterministic responsibilities are explicit.
- **AC-07:** Each backlog item identifies repository ownership and observable acceptance criteria.
- **AC-08:** Existing-database evolution, ownership and non-execution boundaries are documented.
- **AC-09:** Explicit PoC deferrals do not delete or silently downgrade original Must requirements.
- **AC-10:** DEV-01 is identified as the next separately approved coding task.
- **AC-11:** GRP-001 foundation is preserved; shared context and authorized checks pass.
- **AC-12:** Deliverables are submitted for human review; do not mark this criterion complete until the owner accepts.

## Source references

`requirements.csv`, `requirements.md`, `traceability.csv`, `uat-traceability.csv`, `open-decisions.md`, `source-register.md`, `system-architecture.md`, `architecture.md`, `security.md`, `engineering-playbook.md`, ADR-001–ADR-012, GRP-001 historical specification/evidence, existing templates and the project-owner GRP-003 authorization request.
