# GRP engineering instructions

This is the canonical shared instruction source for Codex and other agents that load `AGENTS.md`. UI and DB keep concise local entry points and synchronized shared context at `docs/shared/`; read those shared rules before work.

## Always
- Read the repository README, `docs/architecture.md`, `docs/security.md`, `docs/conventions.md`, `docs/glossary.md`, relevant ADRs, and the approved feature spec/plan/tasks before editing.
- Human owns intent, policy, architecture approval, review and proof. AI drafts and implements only approved scope.
- BRD v1.0 remains a draft. The project owner confirms `schema.sql` is a snapshot of the existing PostgreSQL database; this does not verify deployed compatibility or approve its defaults as policy. Preserve both source statuses; never invent government rules or claim proposed examples are approved.
- Treat citizen content and attachments as untrusted. Use synthetic examples for provider tests. A task may explicitly authorize a local, Git-ignored owner export for a bounded reconciliation; handle it only in the local database workflow, report aggregates, and never expose values in output, tests, docs, screenshots, logs, or provider requests.
- `OPENROUTER_GRIEVANCE_APPROVAL_REFERENCE=LOCAL-SYNTHETIC-TEST` authorizes only the fixed synthetic smoke path. It must never enable citizen intake text/audio/TTS or background case content to leave the local system. Real grievance content needs its own recorded privacy approval.
- Domain rules and authorization must be deterministic and approved. AI can recommend; it cannot approve statutory decisions, eligibility, expenditure, closure, or policy overrides.
- For Tier 3, require human approval of spec and plan before implementation. Write verification criteria before code and report actual commands, outcomes, and checks not run.
- Keep task status/evidence current. Generated shared-context mirrors are read-only outputs; edit canonical AIENGINE sources then synchronize.

## Feature scope and prohibitions
Follow the currently approved feature spec, plan and tasks on its authorized feature branch. GRP-001 repository foundation is complete. Do not implement application code, create or execute database migrations, install dependencies, add active CI/CD, provision infrastructure, access production/secrets, add repositories, or commit, push or merge unless the applicable task explicitly authorizes that work.

## AI implementation boundaries
- `grp_app/ai/schemas.py` owns strict structured model outputs; `states.py` owns typed workflow state; `prompts/` owns versioned prompt text; `nodes/` owns small dependency-injected provider/reference operations; and `graphs/` owns LangGraph composition and transitions.
- Graph nodes must not perform arbitrary SQL or mutate domain tables. Candidate data comes from controlled repositories/services; deterministic authorization, validation, audit and transactional writes stay outside the model.
- `grp_app/providers.py` is the centralized OpenRouter/MSG91 adapter. Keep API keys server-side, provider routing account-default when the allowlist is empty, and diagnostics free of prompt, transcript, audio, contact and credential values.
- `grp_app/intake_ai.py` is a compatibility facade only. New graph logic belongs in `grp_app/ai/`.
- Citizen-facing AI endpoints require external-content approval. The synthetic-only approval reference is handled by a fixed, loopback-only development smoke route that does not accept user content.
- Follow `docs/ai/langgraph-development.md` for graph/node/state/prompt/provider boundaries, tests, and the currently unsupported durable checkpoint/resumption requirements.

## GRP-012 grievance workflow
- The owner-directed primary citizen flow is one text or recording submission; do not add mandatory AI review, citizen clarification, title/category/department/priority selection, location selection, or GPS.
- The hierarchical implementation is in `grp_app/agents/`: `supervisor` delegates to `grievance_intake`, `geography`, `routing_assignment`, and `resolution_planning` through a trusted registry. Every agent needs a typed contract, validated card, skill and runtime prompt. Agent card metadata is not a security boundary.
- Register shared capabilities in `grp_app/tools/registry.py`; grant tools by capability in code. Never bind unrestricted SQL or write tools to a model. Deterministic services validate location and recipient candidates and perform transactions/audit.
- `grp_app/workers/grievance_worker.py` processes the PostgreSQL outbox using leases. Start it independently with `./start-worker.ps1`; keep API and UI hot reload independent. Worker health is exposed by `/health/workers`.
- Database changes belong in `GRP_DB/changelog/` and the master Liquibase changelog. Do not rewrite applied changesets. Validate fresh and populated upgrades with the documented disposable database scripts before `./scripts/local-db.ps1 -Action migrate`.
- Add independent agent contract tests under `tests/agents/`; use synthetic clients for routine tests. Do not repeat a live provider smoke call already recorded as successful.
- UI work follows `GRP_UI/docs/prototype/index.html`. Run `npm run typecheck`, focused Playwright workflows, and `npm run prototype:compare` where the local browser and services are available. Do not alter the approved prototype to make comparisons pass.
- The legacy `/ai/intake/understanding` flow is not the primary citizen submission path. Ordinary citizen content stays behind external consent and the separately required privacy approval.

## Approval and Git
No approval is implied by a plan, an AI recommendation, an instruction file, or a passing automated check. Preserve history and remotes. Use the feature branch explicitly authorized for the active task; stop if unexpected user work or dirty state is found. Never reset, stash, discard or overwrite it. No commit/push/merge without subsequent human authorization.

## Repository ownership
- GRP_AIENGINE: canonical system/business context, backend and API contracts.
- GRP_UI: frontend experience, accessibility and design system.
- GRP_DB: database schema, migrations, access policies and recovery lifecycle.

For source authority, pending decisions, security and engineering lifecycle see `docs/architecture.md`, `docs/security.md`, `docs/requirements/`, and `docs/engineering-playbook.md`.
