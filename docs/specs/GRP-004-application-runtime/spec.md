# GRP-004 / DEV-01 — Application Runtime

**Status:** Approved implementation scope supplied by project owner. Human acceptance remains pending.

## Objective

Deliver a reproducible local GRP runtime across GRP_AIENGINE, GRP_DB, and GRP_UI using FastAPI, LangGraph, PostgreSQL 17, Liquibase, Expo, React Native, React Native Web, and TypeScript.

## Scope

- Initialize the three authorized feature branches from fetched `origin/main`.
- Adopt the owner-approved Neon schema export as an immutable, checksum-verified database baseline.
- Bootstrap disposable PostgreSQL locally and manage schema evolution only through Liquibase.
- Implement a minimal health/readiness API and a deterministic, validated mock LangGraph workflow.
- Implement a minimal Expo web/native submission experience using the generated API contract.
- Add reproducible configuration, lockfiles, startup scripts, and automated verification.

## Boundaries

Use synthetic inputs only. Do not connect to Neon, use production credentials, call external AI services, create citizen accounts, or implement authentication, registration, policy decisions, routing, notifications, or other DEV-02/later capabilities. Do not commit, push, open PRs, or merge. The BRD remains draft and PoC directions do not constitute government policy approval.

## Acceptance evidence

AC-01 through AC-18 from the approved GRP-004 request are tracked in `verification.md`. A failed or unavailable runtime check remains failed/not run; it is not inferred from source inspection.
