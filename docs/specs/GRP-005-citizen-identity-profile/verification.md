# GRP-005 verification and evidence

Status: local citizen identity implementation is integrated; administrator/staff provisioning and full acceptance remain in progress. Code and local synthetic tests do not replace owner, security, privacy, domain or accessibility review.

## Recorded implementation evidence

| Check | Result | Scope and limits |
|---|---|---|
| Owner-authorized provider operation | Owner reports real MSG91 OTP delivery and verification work. | This continuation made no MSG91 request. Per-country, channel, localization and mobile-device evidence is not recorded here. |
| API/security regressions | `python -m pytest tests/test_api.py tests/test_providers.py tests/test_identity_ai_contracts.py -q -p no:cacheprovider`: 52 passed. | Includes safe validation/error responses and provider request contract; test providers are synthetic. |
| Citizen identity DB integration | `GRP_DB/scripts/test-fresh-liquibase.ps1`: synthetic registration without a session, separate mobile login, email verification, profile persistence, challenge replay/binding, expiration, rate limit and logout passed. | Runs against disposable PostgreSQL; provider is synthetic. |
| Migration integrity | Fresh install applied all 17 changesets, `validate` succeeded, repeat update ran zero changesets, approved reference counts/geographic API passed. | Includes GRP-004 baseline and current GRP-005/006 schema. |
| Populated upgrade/concurrency | `GRP_DB/scripts/test-identity-upgrade.ps1`: synthetic legacy user values remained unchanged, no unverified contacts/addresses were inferred, and concurrent challenge claims produced exactly one winner. | Disposable PostgreSQL; this does not cover every recovery/failure-injection case. |
| Persistent local database | `GRP_DB/scripts/local-db.ps1 -Action migrate` verified a local backup and applied GRP-006 to local `grp_dev`; API runtime reports database ready and Liquibase tracking. | Hosted Neon was not accessed. |
| UI | `npm run typecheck`; `npm run e2e -- --workers=1`: 7 passed; `npm run web:build` exported 8 routes. | Browser E2E uses synthetic OTP/provider responses. No Android/iOS device run. |
| Real AI integration | One explicitly authorized synthetic OpenRouter/LangGraph request returned schema-valid output with account-default routing. | One request only; no citizen content; no retries. Does not approve processing real citizen data. |
| Shared docs/contracts | OpenAPI and generated UI types updated; `scripts/sync_context.py --check` passed (25 mirrored files). | UAT-01–25 now retain unavailable historical provenance as an explicit marker, so the verifier has no dependency on `GRP_foundation_review/traceability.csv`. Original source content/checksums remain unverified. |

## Acceptance still outstanding

- Secure first-administrator bootstrap and administrator-controlled citizen/staff provisioning, officer/supervisor role mapping, staff mobile/official-email verification, and role-based staff routes.
- Real-provider evidence by channel, country and locale, and successful device-level web/mobile checks. The owner previously reported OTP working; this agent did not repeat or charge for an OTP.
- Accessibility and localization review, platform checks, migration failure/forward-recovery tests, and required architecture/security/privacy/domain reviews.
- End-to-end business workflows beyond citizen submission/history, including routing, officer work, supervision, resolution, citizen confirmation and closure.

These items remain open rather than being inferred from synthetic tests or from the current user session. No production, hosted database or release claim is made.
