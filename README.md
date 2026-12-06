# GRP_AIENGINE
AI-enabled Government Resource Planning backend, business services, LangGraph agents, APIs and orchestration.

## Repository foundation
GRP_AIENGINE is the canonical owner of shared GRP architecture, business requirements, glossary, ADRs, engineering instructions and shared context. The approved technical direction does not mean technology validation or government/security/cloud approvals are complete. The BRD is draft and the original PDF is authoritative. Read `AGENTS.md`, `docs/architecture.md`, `docs/security.md`, `docs/requirements/`, `docs/engineering-playbook.md`, and relevant ADRs before work.

## Local DEV-01 runtime

Python 3.12.14 is pinned. Install with `uv sync --frozen --extra dev`. Copy `.env.example` to `.env` and set `DATABASE_URL` to the local `grp_app` connection. Copy `GRP_DB/.env.example` to `GRP_DB/.env` and set random local-only passwords. From this repository, run `./start-local.ps1` to start PostgreSQL, apply Liquibase, and launch FastAPI and Expo; override ports with `./start-local.ps1 -ApiPort 8001 -WebPort 8083`. Database host port is set in `GRP_DB/.env`; `EXPO_PUBLIC_API_URL` configures another reachable backend address. Run `./test-local.ps1` for the backend, PostgreSQL, TypeScript, and browser integration checks. Run `./stop-local.ps1` to stop local processes and the PostgreSQL container while retaining its volume.

Default addresses: Expo `http://127.0.0.1:8081`, FastAPI `http://127.0.0.1:8000`, Swagger `http://127.0.0.1:8000/docs`, liveness `/health/live`, readiness `/health/ready`, and runtime status `/api/v1/runtime/status`. The development-only synthetic workflow is `POST /api/v1/runtime/workflow`; the preview alias is `POST /api/v1/intake/preview`. API status reports PostgreSQL catalog readiness, Liquibase tracking-table presence, compiled workflow availability, and the deterministic mock provider. OpenAPI is at `/openapi.json`; export the checked-in contract with `uv run python scripts/export_openapi.py`, then regenerate UI types from `GRP_UI` with `npm run api:generate`.

All workflow input is synthetic. The mock provider makes no external AI calls and makes no government decision. The app does not create a grievance. `uv.lock`, `package-lock.json`, Python 3.12.14 and Node 22.19.0 pin the development toolchain. From the workspace root, run `python GRP_AIENGINE/scripts/sync_context.py --check` and `python GRP_AIENGINE/scripts/verify_docs.py`.
