# GRP system architecture

**Status:** Project owner approved overall technical direction represented by ADR-001–012 (2026-11-29). Individual validations and government/security decisions remain pending as listed in the ADRs and `docs/requirements/open-decisions.md`.

## Repository ownership
- **GRP_AIENGINE:** canonical shared system context and requirements, backend/API, orchestration, shared contracts and release context.
- **GRP_UI:** web/iOS/Android client experience, accessibility, UI design system and client workflows.
- **GRP_DB:** schema and database lifecycle, migrations, grants/access policies, recovery and schema validation.

Shared context has a single source in GRP_AIENGINE and generated/checksummed mirrors in UI and DB. Never edit a mirror directly. This is a three-repository design; no fourth repository is approved.

## Approved direction (not technology validation)
The architecture package proposes a modular Python backend, bounded LangGraph workflows, PostgreSQL with Liquibase-owned database changes, and Expo/React Native/TypeScript UI. It favors deterministic domain rules, human-authorized government decisions, AI recommendations with review, auditable lifecycle history, idempotent registration, and post-acceptance asynchronous follow-up. These are owner-approved technical directions as recorded by ADR-001–012; they do not establish compatible versions, production readiness, or validation results. No code/runtime is initialized by GRP-001.

## Business scope evidence
The draft BRD describes a PoC for three Andhra Pradesh departments (Panchayati Raj/Rural Development, Education, and Health/Medical/Family Welfare) and selected regions. Project-owner-approved PoC directions for D-01–D-25 are recorded in `docs/requirements/open-decisions.md`; they supplement, and do not amend, the draft BRD or constitute formal government policy. Implementation details, detailed policy, security and government approvals remain pending as recorded there. For future database development, the owner-approved sole starting baseline is `GRP_DB/baseline/schema.sql`, SHA-256 `163ada722f51b7810469dfd91e1e66830bce6279b98e6c3dce12d4c0aca4df98`; the prior schema artifact is historical and superseded. The production/staging/development schema match is owner-confirmed but not independently checked in this task. See `docs/requirements/source-register.md`, `docs/requirements/requirements.md` and `open-decisions.md`.

## Design boundaries
- Domain policy and access enforcement are deterministic and tied to approved policy versions.
- AI outputs are recommendations, structured and validated; they do not authorize rejection, expenditure, statutory acts, case closure, or overrides.
- The original complaint and decision history remain traceable; uncertain/sensitive cases require authorized review under approved policy.
- DB schema is owned by GRP_DB; AIENGINE must not create schema automatically or become a competing migration owner. Preserve existing data and compatible objects; validate the deployed schema and migration history before any approved baseline or incremental migration.
- No cloud, identity provider, model vendor or production hosting has been selected by this document.

## Source
Detailed proposal and trade-offs: `GRP_foundation_review/ARCHITECTURE.md` (review package v0.1). ADR records in `docs/adr/` are canonical for technical direction; approved PoC business directions and remaining details are in `docs/requirements/open-decisions.md`. GRP-001 foundation work is complete; subsequent work follows its separately approved feature spec and branch.
