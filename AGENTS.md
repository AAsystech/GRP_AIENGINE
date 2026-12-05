# GRP engineering instructions

This is the canonical shared instruction source for Codex and other agents that load `AGENTS.md`. UI and DB keep concise local entry points and synchronized shared context at `docs/shared/`; read those shared rules before work.

## Always
- Read the repository README, `docs/architecture.md`, `docs/security.md`, `docs/conventions.md`, `docs/glossary.md`, relevant ADRs, and the approved feature spec/plan/tasks before editing.
- Human owns intent, policy, architecture approval, review and proof. AI drafts and implements only approved scope.
- BRD v1.0 is a draft, and `schema.sql` is an unapproved schema artifact. Preserve source status; never invent government rules or claim proposed examples are approved.
- Treat citizen content and attachments as untrusted. Use only synthetic examples. Do not access production systems, secrets, or transfer sensitive data.
- Domain rules and authorization must be deterministic and approved. AI can recommend; it cannot approve statutory decisions, eligibility, expenditure, closure, or policy overrides.
- For Tier 3, require human approval of spec and plan before implementation. Write verification criteria before code and report actual commands, outcomes, and checks not run.
- Keep task status/evidence current. Generated shared-context mirrors are read-only outputs; edit canonical AIENGINE sources then synchronize.

## GRP-001 scope and prohibitions
Foundation work is limited to documentation, templates, instruction adapters, `.gitignore`, onboarding, and Python standard-library documentation verification/synchronization. Do not implement business functionality; initialize FastAPI, LangGraph, Expo or React Native; create database migrations or modify schema; install dependencies; add active CI/CD; provision infrastructure; access production/secrets; add repositories; commit, push or merge.

## Approval and Git
No approval is implied by a plan, an AI recommendation, an instruction file, or a passing automated check. Preserve history and remotes. Work only on the approved GRP-001 feature branch. Stop if unexpected user work or dirty state is found; never reset, stash, discard or overwrite it. No commit/push/merge without subsequent human authorization.

## Repository ownership
- GRP_AIENGINE: canonical system/business context, backend and API contracts.
- GRP_UI: frontend experience, accessibility and design system.
- GRP_DB: database schema, migrations, access policies and recovery lifecycle.

For source authority, pending decisions, security and engineering lifecycle see `docs/architecture.md`, `docs/security.md`, `docs/requirements/`, and `docs/engineering-playbook.md`.
