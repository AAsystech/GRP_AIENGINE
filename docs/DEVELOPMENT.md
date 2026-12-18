# FixZup — GRP_AIENGINE Development Guide

## 1. Purpose

This guide describes the supported local development workflow for the backend. Follow `AGENTS.md` for engineering and Git boundaries, `REQUIREMENTS.md` for acceptance criteria, `ARCHITECTURE.md` for technical design and `DECISIONS.md` for approved decisions. Use `BACKLOG.md` to identify authorized outstanding work. Commands are for the target implementation; do not assume a capability is implemented merely because its command is documented.

## 2. Local prerequisites

- Windows PowerShell, Git, Python 3.12 and uv.
- FFmpeg and ffprobe on PATH for bounded audio and image validation. If either is unavailable,
  recording and image uploads fail closed; PDF validation uses the locked Python dependency.
- Docker Desktop/Compose and the prerequisites described by the sibling GRP_DB repository.
- The three sibling repositories under a common workspace: `GRP_DB`, `GRP_AIENGINE`, `GRP_UI`.
- Local-only database credentials; configured MSG91 account/widget and OpenRouter API credentials for authorized provider tests.

The backend requires no separate worker terminal, Redis, Celery, cloud storage or externally hosted database. The UI has its own development workflow in GRP_UI.

Verify the local tools:

```powershell
git --version
uv --version
uv python install 3.12
```

Run backend commands from the GRP_AIENGINE root. Check the current branch and working tree before making changes. Preserve human changes and follow the Git restrictions in `AGENTS.md`.

## 3. Start or verify the local database

GRP_DB owns schema initialization, Liquibase, seed data, native checkpoint initialization and reset operations. Read its current `README.md` and use its supported commands. Configure its own `.env` and checkpoint setup prerequisites if this is a new environment; retain existing secrets and database contents. The initialized database uses the administrator identity configured by the owner, not a backend bootstrap endpoint.

From the workspace root, after completing GRP_DB's prerequisites:

```powershell
Set-Location .\GRP_DB
.\scripts\local-db.ps1 -Action init
.\scripts\local-db.ps1 -Action verify
Set-Location ..\GRP_AIENGINE
```

Initialization is non-destructive and should recognize an already initialized compatible database. If only verification is needed, run `verify`. Do not reset or recreate the developer database to fix a backend error. Stop if the Docker target, port, schema or migration history is incompatible. GRP_DB's README is authoritative if its commands change.

Expected backend connection: `127.0.0.1:55435/grp_dev`, runtime user `grp_app`. Do not connect using the migration role, legacy database, hosted Neon or production credentials. Do not call framework schema setup from the backend.

## 4. Python environment and dependencies

The backend uses `pyproject.toml`, `uv.lock` and `.python-version` as its dependency and Python-version sources of truth. Install the locked environment from the repository root:

```powershell
uv sync --locked
uv run --locked python --version
```

Use `uv run` for project commands; manual virtual environment activation is unnecessary. Do not install untracked dependencies with ad hoc pip commands. When an authorized dependency change is needed, use uv to update the project declaration and lockfile together, review the resolved versions and run applicable verification. Check compatibility with GRP_DB's initialized LangGraph checkpoint packages and review security advisories. A successful resolver is not proof of runtime compatibility. Do not run unrestricted upgrades or weaken dependency checks to make an installation pass.

## 5. Environment configuration

Create `.env` from `.env.example` only when it does not already exist:

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Populate the template locally. The approved minimum variables are:

```dotenv
APP_ENV=development
DATABASE_URL=postgresql://grp_app:<password>@127.0.0.1:55435/grp_dev
MSG91_AUTH_KEY=
MSG91_WIDGET_ID=
OPENROUTER_API_KEY=
OPENROUTER_REASONING_MODEL=openai/gpt-6-luna
OPENROUTER_STT_MODEL=openai/whisper-large-v3
IDENTITY_CHALLENGE_ENCRYPTION_KEY=
IDENTITY_BINDING_HMAC_KEY=
IDENTITY_SESSION_HMAC_KEY=
DEV_EMPLOYEE_AUTO_LOGIN=false
```

Replace placeholders with actual local values; percent-encode special characters in URI credentials. Obtain provider credentials from the account owner. Never overwrite a populated `.env`, commit credentials or request that secrets be pasted into a chat. If cryptographic keys are missing, the developer can generate each independently in a private local terminal using:

```powershell
uv run --locked python -c "import base64,secrets; print(base64.b64encode(secrets.token_bytes(32)).decode('ascii'))"
```

Run once per missing key, paste the generated values into the corresponding local fields, and keep terminal output private. Do not rotate existing keys casually: outstanding challenges and sessions can become invalid. Keep all non-secret defaults in typed `grp_app/config.py` unless an override is needed.

Reasoning requests default to the single OpenRouter provider slug `openai`, with fallback disabled. If an owner deliberately configures another reasoning model, the optional `OPENROUTER_REASONING_PROVIDER` override must name one compatible provider slug; an unavailable or incompatible route fails instead of switching providers. This override is not a credential and does not change the separate authorization requirement for external content. The transcription endpoint does not expose equivalent per-request controls; owner-approved local synthetic transcription may use its provider-managed routing with the required privacy preferences and no automatic model switching.

Set `DEV_EMPLOYEE_AUTO_LOGIN=true` only for the explicitly authorized isolated local environment and approved seeded employee accounts. It remains false in the checked-in template; the implementation must reject bypass outside its allowed boundary. Use normal MSG91 authentication for citizens and administrators. An API key or a client consent flag does not authorize transmission of real citizen information. Live AI development uses only authorized synthetic content; real-content processing remains blocked until separately approved safeguards are implemented.

The local employee test path reads the approved `GRP_DB/seed/seed.sql` in place and checks its pinned
fingerprint and the current employee record. A missing or changed seed disables direct sign-in.
The login-challenge response for a permitted test sign-in is immediately `authenticated` with a
session cookie and an `officer` landing value, instead of a challenge ID. GRP_UI must handle that
response during its separately authorized integration work.
The migrated access response uses database account-type and designation codes such as `GOVT_EMP`
and `GP_SECRETARY`; the current UI's legacy `OFFICER`/`ADMINISTRATOR` role assumptions need
reconciliation in that integration stage. Backend permissions remain enforced on each operation.

## 6. Start the backend

From the GRP_AIENGINE root:

```powershell
uv run uvicorn grp_app.main:app --reload
```

One Uvicorn serving process starts both REST APIs and the lifespan-managed asynchronous AI worker. Do not start a second worker separately or enable multiple serving workers for this local baseline. Use the single command to restart the backend when configuration changes. Stop with Ctrl+C and allow graceful resource cleanup. Interrupted AI runs remain eligible for recovery under the lease and checkpoint rules in `ARCHITECTURE.md`.

| Local resource | Address |
|---|---|
| API | `http://127.0.0.1:8000` |
| Swagger | `http://127.0.0.1:8000/docs` |
| OpenAPI | `http://127.0.0.1:8000/openapi.json` |
| Liveness | `http://127.0.0.1:8000/health/live` |
| Readiness | `http://127.0.0.1:8000/health/ready` |
| Worker health | `http://127.0.0.1:8000/health/workers` |

Check from a second terminal or browser while the server is running:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health/live
Invoke-RestMethod http://127.0.0.1:8000/health/ready
Invoke-RestMethod http://127.0.0.1:8000/health/workers
```

Liveness is not evidence of database readiness, healthy background processing or provider access. Verify each independently. Keep loopback binding for the approved local test-login mode. Do not expose this mode on a network to test a physical mobile device.

## 7. Development and testing

Implement small complete changes within the authorized scope. Read relevant source, contracts and tests; use sibling repositories as references instead of duplicating their documentation. Maintain typed request/response models and agent contracts. Test behavior through public service boundaries, real repositories and agent interfaces, rather than depending on incidental model output or internal file structure.

Organize tests under `tests/` using the repository's actual test configuration. Use injected fakes for isolated provider and failure tests, never a runtime mock fallback. Use disposable storage directories for file tests and an isolated or expressly authorized local PostgreSQL test target. Test setup must not alter schemas, reseed the main developer database, delete unrelated data or modify real accounts. Use the existing GRP_DB-supported initialization workflow for isolated database fixtures, with human authorization for any additional resources. Tests that require real provider calls must be explicit opt-in, bounded and use permitted synthetic data; do not make paid network calls from the default unit suite.

For an explicitly authorized live OpenRouter connectivity check, run
`uv run --locked python -m scripts.verify_synthetic_openrouter`. It sends one fixed fictional
English text request, applies the configured privacy routing and checks returned model identity.
Pass `--tool-call` for one separate native tool-call check; it does not execute the tool. The
`--audio <path>` check accepts only a hash-pinned, authorized synthetic WAV or WebM and uses
OpenRouter-managed transcription provider routing with required privacy preferences. If the response omits the model,
the verifier checks bounded generation metadata; it reports the model unverified if that metadata
is unavailable or mismatched, even when the transcript contains the expected terms. These checks do
not verify database-grounded tool execution or assignment quality.

### Standard verification commands

```powershell
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pytest
```

Run targeted tests during development using actual test paths or `pytest -k <expression>`. Use a formatting command only when needed for authorized files; avoid unrelated repository-wide reformatting. Define actual test markers/configuration as needed for integration and live-provider suites, document their runnable commands here once implemented, and make network/database prerequisites explicit. Do not report skipped tests as passing. If a required fixture, credential or dependency is unavailable, report the specific coverage gap.

### Minimum verification coverage

| Area | Required evidence |
|---|---|
| Identity | Registration, independent contact verification, OTP binding/expiry/replay/rate limits, opaque sessions, logout, account isolation and local employee bypass restrictions. |
| Submission | Text and recorded audio use a single durable submission flow; ticket and AI run exist before processing; identical idempotent retry does not duplicate records; conflicting retry is rejected. |
| Storage | Private audio/evidence, safe filenames, format/size/duration validation, access control, failed-write cleanup and recoverable original recording. |
| AI understanding | Representative synthetic English and Telugu text/audio; coherent extracted facts and dynamic categories; malformed model output and bounded failure handling. |
| Geography | Actual hierarchy searches; spelling, pronunciation and transliteration variations; missing-location assumption recorded; irreducible ambiguity stays unresolved. |
| Routing | Actual departments and eligible employees; no predefined routing matrix; invalid IDs, unavailable employees and jurisdiction mismatch rejected. |
| Persistence | Real local database evidence for ticket, assignment, timeline, attachment metadata, AI run, child executions and applicable audit/checkpoints. |
| Worker | Concurrent claim protection, lease renewal/expiry, stale-worker fencing, exclusive checkpoint execution, restart/resume, idempotent replay and API responsiveness. |
| API access | Citizen sees only own grievances; employee sees authorized assigned grievances; protected file access and administrative boundaries enforced. |
| Privacy | Authorized synthetic external content only; provider restriction failures handled safely; no secrets or raw audio in logs/checkpoints. |

Follow the acceptance criteria in `REQUIREMENTS.md` and verification gates in `ARCHITECTURE.md`. Backend tests, real local database tests, permitted live-provider tests and later UI/device acceptance are distinct categories of evidence. A passing mock test is not proof of model accuracy or actual assignment persistence.

## 8. Local end-to-end smoke test

1. Confirm database readiness and worker health; use approved synthetic accounts and grievance content.
2. Complete a permitted registration/login flow and retrieve the citizen profile.

3. Submit a synthetic text grievance with a unique idempotency key. Verify the returned ticket reference and initial durable database records before AI completion.
4. Submit a synthetic audio grievance through the same endpoint. Verify the private original recording and corresponding attachment metadata.
5. Retrieve grievance status while the worker processes. Confirm actual model and tool execution, resolved geography (or truthful uncertainty), department and assignment evidence.
6. Confirm the assignment in PostgreSQL, including actual employee identity, current assignment, timeline and AI execution records. Check that the citizen API returns the persisted information.
7. Sign in as the assigned approved seeded employee using the permitted local test path; verify their assigned grievance and denial of unrelated access.
8. Exercise a controlled interruption/restart and identical submission retry in an isolated test scenario. Verify recovery and no duplicate tickets or current assignments.
9. Exercise unresolved and failure cases; confirm the accepted grievance remains durable and the API does not claim a fabricated assignment.

For an isolated database-backed identity check, `uv run --locked python -m scripts.verify_synthetic_identity` commits a labeled fictional account using a reserved fictional phone number and an `example.invalid` email. The process disables external provider credentials, injects a test provider, verifies separate phone and email sessions, and revokes those sessions. It retains the labeled account and audit records for review. With the explicit `--grievance` option, the process keeps the OpenRouter credential enabled to submit and process one signed fixed fictional text grievance through the real worker. Adding `--audio <path>` instead submits the exact hash-pinned fictional WAV fixture. MSG91 remains disabled and the injected identity provider sends no OTPs. These modes do not verify live MSG91 registration or login.

Use the existing seeded department and employee coverage. Do not invent new departments, employees or jurisdictions to make a smoke test pass. Live provider requests require actual configured access, authorized synthetic input and compatible privacy restrictions. Record the actual test outcome; if the live route is unavailable, distinguish it from successful local/fake-provider tests.

## 9. API contracts and UI integration

FastAPI provides interactive OpenAPI documentation. Once the API starts successfully, export the generated contract from that running local implementation:

```powershell
New-Item -ItemType Directory -Force contracts | Out-Null
Invoke-WebRequest -Uri http://127.0.0.1:8000/openapi.json -OutFile contracts/openapi.json
```

Review the contract diff and verify it matches actual routes. Keep the exported `contracts/openapi.json` current when authorized API behavior changes; do not manually fabricate schema output. Preserve compatible frontend contracts and identify required GRP_UI changes, including direct employee sign-in and any retired pre-submission AI routes. Do not change the sibling UI without explicit authorization. UI and device validation are separate from backend acceptance.

## 10. Local files and operational troubleshooting

`storage/` at repository root contains private uploaded files and is excluded from Git. `grp_app/storage/` contains tracked implementation code. Never mount uploaded files as public static assets or delete the storage directory as ordinary cleanup. Local database metadata and files must remain consistent; handle orphan cleanup through validated operations. If preserving local data, preserve both the database and referenced files. Use private synthetic fixtures; do not commit actual recordings or attachments.

On Windows, filesystem privacy depends on the effective NTFS permissions inherited by `storage/` and its contents; POSIX mode arguments do not establish those permissions. Before handling private recordings on another machine or after changing workspace permissions, have the local administrator verify that only the intended service account and authorized administrators can read the directory and its files. The backend does not change NTFS access rules automatically.

For a non-destructive inventory of up to 1,000 generated files older than 24 hours, run
`uv run --locked python -m scripts.audit_storage`. It reports only counts and never removes files.
Files without a visible database reference are candidates, not proof that deletion is safe: a
transaction may still be in flight or have an uncertain outcome. Review before any cleanup.

| Symptom | Check first |
|---|---|
| Dependency installation fails | Python version, uv lockfile, compatible checkpoint dependency set and actual resolver error. |
| Database connection/readiness fails | GRP_DB verification, Docker context, port 55435, database `grp_dev`, runtime credentials and schema compatibility. Never auto-reset. |
| MSG91 rejects a challenge | Local credentials, widget and permitted channel configuration, normalized contact, sanitized provider response and actual account settings. Never bypass OTP to fix it. |
| Login session disappears | Cookie origin/host, allowed origins, expiry and revocation; native client session handling requires UI verification. |
| Employee auto-login denied | Local mode flag, isolated environment checks, approved seeded account and official email. Do not weaken restrictions. |
| Grievance remains pending | Ticket/AI run status, worker health, next retry, lease, privacy authorization and agent outcome. Do not force an assignment. |
| OpenRouter request fails | Configured model, account access, compatible privacy-restricted route, rate limits and request format. Do not silently switch models/providers. |
| Audio is not processed | Attachment metadata, relative storage key, file presence, supported format/duration and transcription errors. |
| Worker repeatedly fails | Sanitized execution errors, attempt budget, checkpoint compatibility, ownership and recovery guards. Do not delete checkpoints to hide the failure. |

Use correlation IDs, run IDs, ticket references and sanitized errors for investigation. Do not log tokens, OTPs, raw audio, unnecessary private grievance text or credentials. Report a blocker when the approved schema, provider access or environment cannot support a required invariant.

## 11. Completion and review

Before handing work to the owner, review the actual working-tree diff, check generated/runtime files are ignored, run relevant verification, update authorized factual documentation and record remaining work in the backlog when appropriate. Report actual commands/results, limitations, risks and required owner actions. Do not claim completion of untested functionality. Leave implementation changes unstaged and uncommitted for review; publication and deployment remain human responsibilities under `AGENTS.md`.
