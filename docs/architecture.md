# GRP system architecture

**Status:** Project owner approved overall technical direction represented by ADR-001–013 (ADR-013 adds the owner-directed hierarchical grievance-agent design on 2026-12-15). Individual validations and government/security decisions remain pending as listed in the ADRs and `docs/requirements/open-decisions.md`.

## Repository ownership
- **GRP_AIENGINE:** canonical shared system context and requirements, backend/API, orchestration, shared contracts and release context.
- **GRP_UI:** web/iOS/Android client experience, accessibility, UI design system and client workflows.
- **GRP_DB:** schema and database lifecycle, migrations, grants/access policies, recovery and schema validation.

Shared context has a single source in GRP_AIENGINE and generated/checksummed mirrors in UI and DB. Never edit a mirror directly. This is a three-repository design; no fourth repository is approved.

## Approved direction (not technology validation)
The architecture package uses a modular Python backend, bounded LangGraph workflows, PostgreSQL with Liquibase-owned database changes, and Expo/React Native/TypeScript UI. ADR-013 establishes one Supervisor Agent delegating to registered intake, geography, routing/assignment and resolution-planning specialists for grievance processing. The citizen submits once; the PostgreSQL outbox is the durable work source. Deterministic services own consent, authorization, geography integrity, eligibility, audit, idempotency and persistence. The agents make recommendations only. These are owner-approved technical directions, not government policy, production approval or a claim that every acceptance gate has passed.

## Business scope evidence
The draft BRD describes a PoC for three Andhra Pradesh departments (Panchayati Raj/Rural Development, Education, and Health/Medical/Family Welfare) and selected regions. Project-owner-approved PoC directions for D-01–D-25 are recorded in `docs/requirements/open-decisions.md`; they supplement, and do not amend, the draft BRD or constitute formal government policy. Implementation details, detailed policy, security and government approvals remain pending as recorded there. For future database development, the owner-approved sole starting baseline is `GRP_DB/baseline/schema.sql`, SHA-256 `163ada722f51b7810469dfd91e1e66830bce6279b98e6c3dce12d4c0aca4df98`; the prior schema artifact is historical and superseded. The production/staging/development schema match is owner-confirmed but not independently checked in this task. See `docs/requirements/source-register.md`, `docs/requirements/requirements.md` and `open-decisions.md`.

## Design boundaries
- Domain policy and access enforcement are deterministic and tied to approved policy versions.
- AI outputs are recommendations, structured and validated; they do not authorize rejection, expenditure, statutory acts, case closure, or overrides.
- The original complaint and decision history remain traceable; uncertain/sensitive cases require authorized review under approved policy.
- DB schema is owned by GRP_DB; AIENGINE must not create schema automatically or become a competing migration owner. Preserve existing data and compatible objects; validate the deployed schema and migration history before any approved baseline or incremental migration.
- No cloud, identity provider, model vendor or production hosting has been selected by this document.

## Current AI package boundaries
The backend retains `grp_app/ai/` for bounded intake, speech and compatibility workflows. The hierarchical grievance workflow lives in `grp_app/agents/`; `registry.py` and `registry_core.py` validate five trusted agent cards/contracts and capability-limited tool access. `grp_app/tools/registry.py` is the shared tool registry. `grp_app/workers/grievance_worker.py` claims PostgreSQL outbox work with leases and recovery. `grp_app/providers.py` centralizes OpenRouter and MSG91 transport clients. Some transactional persistence still resides in `grp_app/main.py`; extracting it into repositories/services remains open work, with graph nodes kept free of SQL writes. `grp_app/intake_ai.py` remains a compatibility facade. Package guidance, tests and privacy/checkpoint boundaries are in `docs/ai/langgraph-development.md` and ADR-013.

With `OPENROUTER_GRIEVANCE_APPROVAL_REFERENCE=LOCAL-SYNTHETIC-TEST`, only a fixed fictional development smoke request is sent to OpenRouter. Ordinary citizen text, audio, speech-synthesis inputs and background grievance processing remain blocked until a separate privacy approval is represented by a non-synthetic approval reference. Empty provider allowlists use OpenRouter account-default routing while retaining the configured privacy/fallback request options.

## Source
ADR records in `docs/adr/` are canonical for technical direction; approved PoC business directions and remaining details are in `docs/requirements/open-decisions.md`. The historical review package `GRP_foundation_review/ARCHITECTURE.md` is not present in the three repositories and is not required to understand or validate the current implementation. GRP-001 foundation work is complete; subsequent work follows its separately approved feature spec and branch.
