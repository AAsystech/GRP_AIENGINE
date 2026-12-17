# GRP-012 implementation plan

Implementation proceeds in reviewable cross-repository increments. Do not treat an unverified artifact as complete.

1. Baseline inventory and design record: preserve all three repositories, identify current runtime counts and prototype assets, establish ADR-013 and acceptance checklist.
2. Data contracts and migration: add only incremental schema support for provenance, recorded input and worker ownership/status; retain existing outbox, audit, assignment guards and stored source data. Validate on disposable fresh and populated databases first.
3. Agent runtime: central tool/agent registries, strict cards and typed contracts, bounded Supervisor delegation, four independently testable specialists and deterministic service boundary.
4. Durable execution: worker claims outbox jobs independent of an HTTP request, leases/retry/recovery, health and separate launch command. Do not rely on FastAPI BackgroundTasks.
5. API integration: one citizen POST accepts text or audio, commits the grievance/outbox atomically, returns its reference, then worker resolves geography/routing/planning under consent/privacy gates.
6. Citizen UI integration: one Submit for type/recording, no pre-submit AI or location confirmation. My Grievances renders only persisted facts and honest pending assignment.
7. Staff continuity: preserve authorization and existing pages; verify the valid assignment lands in the existing authorized staff queue. Do not simulate eligibility.
8. Verification: unit, API, security, migration, concurrency, recovery, UI type/build/e2e, accessibility and prototype comparisons. Use fictional synthetic provider input only within the explicit authorization bound. Do not process FZU-13 externally.
9. Documentation and handoff: update source context, generated mirrors, API types, tasks and evidence. Apply a migration to persistent local PostgreSQL only after disposable tests and backup/restore verification.
