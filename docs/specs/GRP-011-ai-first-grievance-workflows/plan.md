# GRP-011 implementation plan

**Status:** Owner-authorized implementation on the existing feature branches. Privacy/security and business decisions remain independent gates. One bounded, owner-authorized OpenRouter request with fixed fictional text was completed through the loopback smoke route; no real citizen data was sent. No MSG91 call, hosted database change, or Git operation was made in this checkpoint.

## Delivery sequence

1. **Baseline and traceability.** Record clean feature branches, current API/DB/UI behavior and persistent database counts. Preserve all user data and the immutable baseline. Keep synthetic-only examples.
2. **Prototype design system.** Extract the exact embedded logo/artwork; build reusable FixZup design tokens, responsive shells, role navigation, language switching and modal primitives. Move citizen profile/messages off the home and remove public bootstrap entry.
3. **Bounded AI/provider ports.** Add typed OpenRouter audio transcription/speech and structured LangGraph pre-registration/post-registration workflows. Define database-reference inputs and schema validation. Add an explicit privacy approval setting defaulting off; never expose credentials or provider content in diagnostics. Exercise only the owner-authorized fixed-fictional smoke request; keep real grievance content gated until privacy approval is recorded.
4. **Transactional intake evolution.** Add an additive Liquibase changeset after disposable fresh/populated tests. Persist citizen-approved original narrative, confirmed incident area or pending-location state, safe validated recommendation provenance, status/audit and an idempotent processing outbox with narrow API permissions. Preserve existing create/list and identity behavior.
5. **Citizen vertical flow.** Implement Speak/Type modal, cross-platform recording/playback/re-recording and permission fallback, optional foreground location, attachment selection, clarification, citizen review/confirmation, submission, detail/progress and Messages/Profile destinations. Keep location sources separate.
6. **Routing and staff workspaces.** Query only current eligible database-backed department/category/officer/jurisdiction/availability/workload references. Validate AI recommendations. Add permitted officer/supervisor review, plan, activity, evidence, coordination, escalation, resolution and citizen-confirmation APIs and views. Missing staff or unresolved approval remains pending; no invented assignment/policy.
7. **Administration.** Connect admin dashboards, staff/citizen provisioning, departments/jurisdictions, user access, policy administration, audit, AI governance and review coverage to existing protected APIs. Do not create administrative shortcuts.
8. **Integrated verification.** Synthetic UI/API/LangGraph/DB tests for English text and Telugu voice; provider failure, unclear/false location, invalid category/officer, no availability, duplicate/concurrent retry, authorization/data isolation, audit rollback, persistence/refresh and database upgrades. Compare screenshots with v1.5 on desktop/mobile. Run regression and documentation/contract checks.
9. **Persistent local rollout.** Only after disposable Liquibase fresh, populated-upgrade, repeat, rollback/forward-recovery and permission checks pass, run the existing `GRP_DB/scripts/local-db.ps1 -Action migrate` command. Verify only counts/IDs from newly generated synthetic records and do not read pre-existing grievance contents.

## Design constraints

- `GRP_DB` owns schema and Liquibase. Never edit `baseline/schema.sql` or an applied changeset.
- FastAPI owns authorization; React Native controls only presentation.
- Existing `grp_api.create_grievance` advisory-lock/idempotency/audit guarantees are retained or extended atomically.
- The model sees only context returned by explicit database queries or safe candidate lists. Model-suggested IDs are treated as untrusted and checked in the same persistence transaction.
- Do not assign if no current role, verified contacts, active membership, department jurisdiction, matching staff jurisdiction or explicit availability data supports assignment.
- Do not activate an unapproved SLA, priority policy, sensitive-case policy or human decision.
- Database reference codes/relationships and legacy roles are immutable inputs, not replaced by generated values.
- Local assets and synthetic test data remain within the three existing repositories.

## Migration test oracle and recovery

- Fresh disposable PostgreSQL: `liquibase update`, `validate`, schema/grants checks, repeat `update` (zero new changesets).
- Populated disposable PostgreSQL: run prior migrations/reference initialization, add synthetic citizen/staff fixtures, apply additive changeset, compare all pre-existing counts/keys/relationships, verify no implicit assignments.
- Negative checks: `grp_app` cannot read raw audit/AI internals or private content tables; callers cannot assign out-of-scope identifiers; invalid state transition, cross-citizen read and invalid replay fail.
- Concurrency checks: same idempotency key has exactly one ticket/outbox; outbox has one lease owner; conflicting request digest is denied.
- Audit failure injection: submission or assignment transaction rolls back its business rows when audit write fails; post-registration processing failure preserves the registered grievance and retryable outbox.
- Before persistent migration, use the established local backup/restore procedure. For errors, stop at the failed transaction and use only reviewed forward repair; do not drop, restore over or delete existing state.

## Implementation task order

Tasks T01–T03 document, baseline and design. T04–T06 cover providers, graph and DB. T07–T10 cover the citizen journey and tracking. T11–T14 cover role workspaces, APIs and routing. T15–T17 cover lifecycle/admin. T18–T20 cover integrated, regression, docs and persistent local verification. Detailed statuses/evidence are in `tasks.md` and `verification.md`.
