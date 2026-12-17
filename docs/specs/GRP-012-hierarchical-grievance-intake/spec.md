# GRP-012 — Single-submit grievance intake and hierarchical processing

**Status:** Owner-directed implementation, 2026-12-15. Existing feature branches only. Local non-destructive database changes are authorized. Provider processing is limited to explicitly authorized synthetic content unless a separate applicable privacy approval exists. Hosted database, deployment and Git publication remain unauthorized.

## Authority

This specification records the project owner's 2026-12-15 direction and supersedes conflicting citizen-flow requirements in GRP-011. It preserves the existing FastAPI, LangGraph, PostgreSQL/Liquibase and Expo/React Native stack, the v1.5 FixZup prototype, data, identity security and audit controls. It does not change the approved prototype or historical records.

## Citizen requirements

The citizen signs in, opens Submit Grievance, chooses type or recording, submits once, receives a reference, and tracks it in My Grievances. No title, category, department, priority, location selection, AI clarification, transcription review or GPS access is required. The original narrative and accepted recording are retained with the grievance. Consent and the external-content privacy gate remain mandatory; lack of consent/provider availability must not prevent grievance acceptance and must result in a truthful internal pending state.

Location precedence is (1) a location mentioned in the narrative and matched against authoritative civil geography, (2) registered geography to disambiguate, (3) registered current address as a routing assumption, (4) unresolved internal intake. Preserve the original location wording and provenance (`AI_EXTRACTED`, `REGISTERED_ADDRESS_DEFAULT`, `STAFF_CORRECTED`, `UNRESOLVED`). An AI suggestion is never authoritative until a database match is checked.

Assignment preference is an eligible Officer in the responsible department and jurisdiction, then an authorized Supervisor, then a configured departmental intake recipient, then a configured central intake recipient. Persist department recommendation independently from employee assignment. No employee, role, jurisdiction, queue or official relationship may be invented. When no valid recipient exists, keep assignment pending and expose a specific operational reason.

## Processing architecture

Use a LangGraph Supervisor Agent and independently invokable specialists: `grievance_intake`, `geography`, `routing_assignment`, and `resolution_planning`. A trusted agent registry validates cards, schemas, capabilities and tool access; a shared tool registry enforces allowlists. Global workflow state contains only bounded references/results. Agent-local state is typed and minimized. Models return recommendations; deterministic services perform authorization, eligibility checks, persistence, audit and idempotency. Delegations, tool calls, model calls, output size and retries are bounded. Future agent extension points are documented, not implemented as empty packages.

The PostgreSQL outbox remains the source of durable work. A worker must claim with leases, retry/recover after restart, and record health. FastAPI in-process background execution is not the sole delivery mechanism. Raw audio is private and is not available to citizens or model state after its authorized bounded processing step. No external provider call may occur without consent plus the applicable content-processing approval; synthetic-only tests use fictional content.

## Acceptance gates

1. Text and voice use the same single-submit API operation and return a durable reference before AI work.
2. Both forms survive restart, idempotent retry and worker recovery without duplicate cases or assignments.
3. The five required agents have machine-readable cards, skills, runtime prompts, typed contracts and independent tests.
4. The citizen API returns persisted title/summary, location provenance, department, designation, actual assignee only when valid, and an explicit pending reason.
5. The staff queue sees only cases authorized by existing role and jurisdiction policy; citizens see no internal notes.
6. English/Telugu and prototype-aligned responsive pages work without clarification/location-confirmation steps.
7. Migrations pass fresh, populated-upgrade, repeat, access-control, audit and concurrency checks on disposable PostgreSQL before local persistent migration.
8. Synthetic live-provider tests are explicitly bounded, use fictional content, and record sanitized correlation evidence. FZU-13's existing narrative is never re-sent to a provider; stored results may be reused and deterministic routing may be retried safely.

## Baseline limitations to verify

The checked-in checkpoint at the start of this implementation records 31 Liquibase changesets, 126 imported staff profiles, zero active Officer/Supervisor grants, no configured staff jurisdictions, and an earlier FZU-10 checkpoint. These are historical claims, not current runtime evidence. Runtime access is currently unavailable from the implementation shell; refresh all counts before claiming current results. Never create replacement staff or infer authority from source designations.

## Explicitly pending

Official staff jurisdiction and intake-recipient configuration; applicable external-content privacy approval for ordinary citizen content; provider charge authorization beyond the owner's bounded synthetic approval; native Android/iOS recorder validation; any government policy; hosted changes; and production deployment.
