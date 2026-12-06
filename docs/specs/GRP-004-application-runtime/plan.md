# GRP-004 / DEV-01 — Plan

1. Verify baseline identity and repository status; fetch and create the approved feature branch from each current `origin/main`.
2. Record this scope and verification criteria before code changes.
3. In GRP_DB, preserve the source export byte-for-byte, derive a documented local-portable form, configure local PostgreSQL 17 and Liquibase, and validate schema structure and role boundaries.
4. In GRP_AIENGINE, add a pinned Python runtime, database-backed readiness, API contracts, a deterministic LangGraph mock workflow, and safe error handling.
5. In GRP_UI, add a pinned Expo/React Native/TypeScript runtime and generate a typed client from the backend OpenAPI contract.
6. Start disposable local services, execute repository checks and real cross-layer tests, and record exact evidence and limitations.
7. Synchronize allowlisted shared context from GRP_AIENGINE and leave the uncommitted feature branches ready for owner review.

## Safety

Only localhost-bound disposable resources and synthetic records are in scope. Production/Neon connections and deployment commands are excluded. No destructive operation may target an unverified resource. No commit, push, PR, or merge is authorized.
