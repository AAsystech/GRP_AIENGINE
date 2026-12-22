# GRP_AIENGINE — FixZup

GRP_AIENGINE is the backend and AI orchestration engine for FixZup, a public-service grievance application. Citizens report issues through text or voice. AI understands the grievance, investigates its location and discovers the appropriate government department and employee. The backend validates and persists the assignment and makes the result available to the citizen and employee.

## Repository responsibilities

| Repository | Ownership |
|---|---|
| [GRP_AIENGINE](https://github.com/AAsystech/GRP_AIENGINE) | REST APIs, identity, authorization, business services, AI agents and background execution |
| [GRP_DB](https://github.com/AAsystech/GRP_DB) | PostgreSQL schema, Liquibase, seed data and database lifecycle |
| [GRP_UI](https://github.com/AAsystech/GRP_UI) | Expo / React Native web and mobile applications |

Keep the repositories as siblings in a common workspace. Each repository owns its implementation and documentation.

## Architecture

The approved backend uses Python 3.12, uv, FastAPI, Uvicorn, Pydantic, Psycopg 3, HTTPX and LangGraph. A single application starts the REST API and a lifespan-managed asynchronous worker. PostgreSQL provides application persistence, a durable AI run queue and native LangGraph checkpoints.

```text
Citizen / Employee / Administrator (GRP_UI)
                    |
          FastAPI + async worker
                    |
             Supervisor Agent
              /      |      \
          Intake  Geography  Routing Assignment
              \      |      /
         Shared tools and services
                    |
               PostgreSQL
```

OpenRouter provides GPT-6 Luna for reasoning and Whisper Large V3 for transcription. MSG91 provides passwordless OTP authentication. Recordings and attachments are stored privately in the Git-ignored root `storage/` directory; PostgreSQL holds attachment metadata and storage references.

OpenRouter processes authenticated citizen grievance text and audio as an integral application capability, subject to the required privacy controls. The transcription endpoint does not expose per-request provider pinning or fallback controls.

The initial milestone targets durable text/audio grievance registration, AI-derived understanding and assignment, citizen tracking and employee access. Routing uses authoritative database records rather than hardcoded issue-to-department mappings. If a valid assignment cannot be established, the grievance remains registered with a truthful unresolved outcome. Current service coverage depends on the seeded departments and employee jurisdictions in Andhra Pradesh.

This is the approved design baseline, not a claim that implementation, provider verification or UI acceptance is complete. See the backlog for verified status.

## Local quick start

Prerequisites for running the application: Windows PowerShell, Git, Python 3.12, uv, Docker Desktop/Compose, and local PostgreSQL, MSG91 and OpenRouter configuration as applicable.

The automated test suite does not require these services to be running or contact them. It may load normal local application settings, but does not establish a database connection or require provider credentials.

### 1. Initialize or verify GRP_DB

Follow the sibling GRP_DB README for first-time database configuration, checkpoint setup prerequisites and administrator identity. From the workspace root:

```powershell
Set-Location .\GRP_DB
.\scripts\local-db.ps1 -Action init
.\scripts\local-db.ps1 -Action verify
Set-Location ..\GRP_AIENGINE
```

The local database is `grp_dev` at `127.0.0.1:55435`, accessed as `grp_app`. Initialization is non-destructive; never reset a database to resolve a backend error. GRP_DB owns migrations and checkpoint schema initialization.

### 2. Configure the backend

From the GRP_AIENGINE root:

```powershell
uv sync --locked
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Populate missing settings in the local `.env` using [DEVELOPMENT.md](docs/DEVELOPMENT.md). Preserve existing secrets. Use the approved model configuration:

```dotenv
OPENROUTER_REASONING_MODEL=openai/gpt-6-luna
OPENROUTER_STT_MODEL=openai/whisper-large-v3
```

`DEV_EMPLOYEE_AUTO_LOGIN` defaults to `false`. Enable it only for approved seeded employee accounts in the isolated local environment. Citizens and administrators always use normal authentication. Grievance processing requires authenticated ownership and the required provider privacy controls; submission does not request per-grievance AI consent.

### 3. Run the backend

```powershell
uv run uvicorn grp_app.main:app --reload
```

One command starts both the API and the background AI worker. No separate worker terminal is required. Stop with Ctrl+C. Follow the GRP_UI README to start the frontend separately.

| Local resource | URL |
|---|---|
| API | http://127.0.0.1:8000 |
| Swagger | http://127.0.0.1:8000/docs |
| OpenAPI | http://127.0.0.1:8000/openapi.json |
| Liveness | http://127.0.0.1:8000/health/live |
| Readiness | http://127.0.0.1:8000/health/ready |
| Worker health | http://127.0.0.1:8000/health/workers |

These commands and endpoints describe the target development workflow. Confirm implementation and readiness before relying on them.

## Verification

```powershell
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run pytest -q
```

`uv run pytest -q` runs the retained automated unit suite. Database and provider interactions are mocked or replaced with test doubles; the suite does not require PostgreSQL, hosted databases, live AI or OTP providers, or other external services. Passing unit tests do not establish application runtime health, database persistence, live provider behavior or end-to-end workflow success. See [DEVELOPMENT.md](docs/DEVELOPMENT.md) for the distinction between unit testing and those separate verification activities.

## Documentation

| Document | Purpose |
|---|---|
| [AGENTS.md](AGENTS.md) | Engineering instructions, scope and Git boundaries |
| [REQUIREMENTS.md](docs/REQUIREMENTS.md) | Product behavior and acceptance criteria |
| [ARCHITECTURE.md](docs/ARCHITECTURE.md) | Technical design and integration contracts |
| [DECISIONS.md](docs/DECISIONS.md) | Approved decisions and rationale |
| [DEVELOPMENT.md](docs/DEVELOPMENT.md) | Setup, development, testing and troubleshooting |
| [BACKLOG.md](docs/BACKLOG.md) | Prioritized work and verification status |

Generated API contracts belong in `contracts/openapi.json`. Consult the relevant documents and actual source before changing the application. Do not duplicate sibling repository documentation. Humans retain responsibility for authorizing material decisions, publishing changes and deployment.
