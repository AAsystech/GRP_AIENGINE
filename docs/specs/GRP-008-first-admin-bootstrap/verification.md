# GRP-008 verification

Status: implemented and locally verified. The persistent local `grp_dev` database has GRP-008 applied.

Implemented in this revision:

- Liquibase function `grp_api.bootstrap_first_application_admin` with fresh-session and verified-contact checks, transaction lock, atomic promotion, role grant and audit-triggered writes.
- Development-only FastAPI endpoint constrained to loopback peer and configured local browser origin, requiring a current citizen session.
- Localized React Native bootstrap route connected to the API and redirected to the role-authorized staff workspace.
- Synthetic integration assertions for rejection cases, role/permission result, dashboard and audit evidence.

Verification evidence:

- Fresh disposable database: all 19 changesets applied; Liquibase validation passed; repeat update had zero changes; approved reference counts and geography API checks passed.
- Synthetic PostgreSQL identity flow passed citizen registration, separate login, profile edit, email verification, first administrator promotion, role/permission resolution, dashboard access, rejection of duplicate promotion, and audit checks for denied requests and role/profile changes. It also retained the existing officer OTP login and work queue checks.
- Populated-upgrade test passed: all 16 later changesets applied over the 3-change baseline; legacy values remained unchanged, no contact or address was inferred, and concurrent challenge claim had exactly one winner. No user role was implicitly seeded.
- Existing local `grp_dev`: `scripts/local-db.ps1 -Action migrate` verified a local backup and applied only GRP-008. `scripts/local-db.ps1 -Action verify` passed Liquibase validation.
- Local API reported `ready` for API/database, `tracking` for Liquibase and `openrouter` provider configuration.
- Backend targeted regressions: 52 passed. UI TypeScript check passed; static export listed 10 routes including `/admin-bootstrap`. Synthetic Playwright bootstrap route test passed (1 test).
- Shared context check passed for all 25 mirrored files. No MSG91 or OpenRouter calls were made as part of GRP-008 verification.

Not implemented by this feature: administrator-created citizen accounts, department/jurisdiction administration, and full grievance lifecycle actions. GRP-009 separately implemented officer/supervisor provisioning and staff contact enrollment; GRP-010 now implements administrator-created citizen accounts. The existing citizen's account was not promoted; bootstrap is available for a locally signed-in account whose contacts meet the verification requirements.
