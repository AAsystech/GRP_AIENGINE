# GRP-012 verification record

## Checkpoint

Date: 2026-12-15 (client time). Existing feature branches only. No hosted Neon access, Git commit/push/merge, deployment, live MSG91 call, or new OpenRouter call was made during this checkpoint. The previously authorized fixed synthetic OpenRouter smoke call had already been used; no citizen or staff grievance content was submitted to a provider.

Repository HEADs observed: AIENGINE `4a0f33a`, UI `1ff5dcb`, DB `30fca56`. All three repositories contain local changes; those changes were preserved.

## Database and Liquibase evidence

Disposable lifecycle evidence from this implementation checkpoint:

- `GRP_DB/scripts/test-fresh-liquibase.ps1`: passed after correcting the synthetic case audit assertion. Fresh installation reached 36 changesets; Liquibase validation and repeat update passed. The owner-approved seed ran twice without duplicate rows and retained its 118,821 source rows and checksum. Geographic API checks returned India, Andhra Pradesh, 28 districts, 118,133 organizational/geographic units and 148 unnamed local bodies. Synthetic identity, one-submit case workflow, routing fallback, isolation, audit, concurrency, rate-limit, and session-expiry assertions passed. The successful disposable database was removed.
- `GRP_DB/scripts/test-supervisor-routing-upgrade.ps1`: passed. A populated 31-changeset database upgraded to 36 changesets; validation and repeat update passed. Existing 126 staff profiles, department memberships, and designation mappings were preserved. Backfill/audit checks each reported 126.
- `GRP_DB/scripts/local-db.ps1 -Action migrate`: passed against the approved persistent local `grp_dev` target after a restore-verified backup. No hosted database was targeted.

Persistent local counts before → after the migration:

| Measure | Before | After |
|---|---:|---:|
| Liquibase changesets | 31 | 36 |
| Users | 353 | 353 |
| Staff profiles | 126 | 126 |
| Staff department memberships | 126 | 126 |
| Geographic/organizational areas | 118,134 | 118,134 |
| Grievances | 7 | 7 |
| Assignments | 5 | 5 |
| Local seed runs | 1 | 1 |

The five incremental changesets cover the durable worker/outbox, single-submit case workflow, supervisor assignment access/routing, and assignment candidate return-type correction. No source seed was reloaded or duplicated. Current active staff application grants: 0; active staff: 0; verified staff contacts: 0; authoritative active staff jurisdictions: 0. One citizen role grant exists. Those values do not permit a genuine staff assignment or a real employee dashboard acceptance test.

## API, identity, and provider evidence

- `GET http://127.0.0.1:8000/health/ready`: HTTP 200 during this checkpoint.
- `GET /health/workers`: worker unavailable. The worker was not started because one real grievance remains queued and sending its content externally lacks verified privacy approval.
- Runtime provider configuration status is not evidence that a live model operation occurred. No external AI call was made during this checkpoint.
- Safe configuration check reported identity and MSG91 enabled, auth key/widget configured, all three distinct 32-byte identity keys configured, and a 20-second provider timeout. No secret values were printed. Database-backed application health was ready. Provider permission/dashboard configuration was not re-probed.
- The supplied sign-in diagnostic reports `operation=provider_verify_access_token category=timeout`, with no HTTP status. In the current source, MSG91 OTP verification is followed by access-token identity validation; the timeout leaves the challenge uncertain and no local session is issued. This failure should map to generic HTTP 503. The adjacent HTTP 400 line cannot be attributed to that warning without a correlation identifier on the response; API errors now include a safe `X-Correlation-ID` and `Cache-Control: no-store`, and a route-level regression verifies the header. Compare the next response header with the sanitized warning before deciding whether the same request still returns 400. No repeat OTP or provider call was made.
- The adapter's `verifyAccessToken` target is now `https://control.msg91.com/api/v5/widget/verifyAccessToken`; the other widget calls remain on `api.msg91.com`. A mocked request-contract test confirms host, path, and body; this endpoint correction has not yet been live-verified.
- Targeted identity regression command: `python -m pytest -q tests/test_providers.py::test_msg91_widget_contract_and_identifier_binding tests/test_providers.py::test_msg91_access_token_timeout_is_uncertain_and_audited_as_provider_failure tests/test_api.py::test_provider_outage_during_login_verification_returns_safe_503_without_session tests/test_api.py::test_identity_provider_failure_returns_safe_correlation_header` — 4 passed.
- Focused backend command: `python -m pytest -q tests/agents tests/test_api.py tests/test_providers.py -k "not development_smoke_route_uses_fixed_fictional_input" --tb=short` — 66 passed. The excluded smoke-route test uses a `tmp_path` fixture, but pytest cannot enumerate the sandbox-protected `C:\Users\bhuva\AppData\Local\Temp\pytest-of-bhuva` directory in this execution environment; that fixed synthetic route was not called.
- Full backend command `python -m pytest -q` exited 1. Tests using protected Windows temporary roots failed with `PermissionError [WinError 5]`; this run is not a full-suite pass. The focused application/agent command above passed, and direct repository documentation checks passed.

FZU-13 was inspected through stored aggregate fields only: it remains `REVIEW_REQUIRED / POLICY_REVIEW_REQUIRED`, with two persisted AI assessments and no active assignment. Its narrative was not printed, reprocessed, or sent to a provider. FZU-12 has one pending `CASE_PROCESSING` outbox row. Do not start the worker until the external-content privacy basis is resolved.

## UI and generated contract evidence

- `python scripts/export_openapi.py` and `npm run api:generate` completed successfully; `contracts/openapi.json` and generated `src/api/schema.ts` reflect the current API.
- `npm run typecheck`: passed.
- Prior focused browser suite: 13 passed. Full `npx playwright test --reporter=line`: 19 passed, 3 skipped because controlled persistent-session fixtures were not configured. These browser submission tests mock the API and do not demonstrate a real provider-backed grievance flow.
- After a test exposed a staff-case render failure when an older/partial response omitted `comments`, `getStaffCase` now normalizes comment, history, and attachment collections to arrays. `GRP_UI`'s `e2e/staff-dashboard.spec.ts` intentionally omits comments on the initial response; `npx playwright test e2e/staff-dashboard.spec.ts --reporter=line` passed all 3 officer/supervisor tests using Playwright's managed Expo server. The database function also returns empty comments as `[]` for new data.
- `npm run prototype:compare`: passed for the existing desktop and mobile sign-in comparison and database-backed country check. Other pages, dialogs, recording states, staff/admin surfaces, and Telugu visual states still need inventory/comparison.
- `EXPO_OFFLINE=1 npm run web:build` (PowerShell environment assignment) bundled the web app and printed `Exported: dist`. The Expo CLI remained alive after export and was interrupted; its final process exit was 1, so the bundle output exists but the command did not complete cleanly.
- `.\.venv\Scripts\python.exe scripts\sync_context.py` and `--check`: passed; 26 canonical shared-context files match both repository mirrors.
- `.\.venv\Scripts\python.exe scripts\verify_docs.py`: passed; required documentation, exact identifiers, traceability, ADR status, links, and shared mirrors verified.
- `git diff --check` in AIENGINE, DB, and UI: passed (Git printed only line-ending normalization warnings).
- The user's existing Expo service on port 8081 was not stopped. A hot reload may not apply `app.json`'s `web.output: single`; restart that UI service if authenticated browser routes still attempt static rendering. The temporary API/Expo browser-test services are task-created and should be stopped after verification.

## Acceptance gates not met

The mandatory citizen milestone is not complete. Real OpenRouter processing for grievance text/audio, a provider-backed registration plus separate sign-in after the reported MSG91 timeout, worker lease/restart recovery, actual employee assignment, staff dashboard handoff, FZU-13 routing completion, and comprehensive English/Telugu visual/accessibility acceptance remain unverified or blocked. MSG91's timeout is a provider/network failure, not evidence of invalid local keys or a reason to issue another OTP automatically. A further live OTP requires fresh bounded test authorization; ordinary grievance content additionally requires valid privacy approval before external processing.
