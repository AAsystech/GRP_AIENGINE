# GRP-008 verification

Status: implemented and verified against fresh, populated-upgrade, and persistent local databases.

Implemented behavior:

- Liquibase function `grp_api.bootstrap_first_application_admin` requires a recent session and independently verified SMS and email contacts, serializes first-admin creation, classifies the account as `system_user`, grants only the Administrator application role, and records transactional audit events.
- Bootstrap does not create a government staff profile or employee designation. System-user type and internal system-role records do not grant application dashboard access without an explicit active application role and permission.
- The development-only FastAPI route is restricted to loopback and the configured local browser origin and requires a current citizen session. The localized UI route uses the API and navigates through role-authorized access.

Verification evidence:

- Fresh disposable PostgreSQL initialization applied and validated all 31 Liquibase changesets. The seed was applied twice, a repeat Liquibase update had zero work, and dependent geography/API checks passed. Synthetic identity, first-admin, staff authorization, grievance, audit, concurrency, rate-limit and session-expiry checks passed.
- Populated-upgrade test passed from the GRP-004 baseline. Legacy user and grievance values remained intact; no contact verification or application access was inferred; concurrent challenge claims had one winner.
- The complete backend regression suite passed: 95 passed, 4 warnings. Regression checks confirmed authorized administrator access and 403 responses from citizen-only grievance, message and geography endpoints.
- The guarded persistent local reset completed after a verified backup was created. It applied all 31 changesets, validated Liquibase, applied the seed twice, and repeated the update with no pending changes. The required `scripts/local-db.ps1 -Action migrate` command also succeeded. Final database state has 352 seed users, 126 staff profiles, four application roles, zero imported application grants, and one seed ledger entry; migration `CREATE` and `TEMP` privileges were revoked after initialization.
- The retained verified pre-reset backup is `GRP_DB/.tmp/backups/grp-dev-cb749b4ba2774be39b393cd9e7b7f6d5.dump`. No hosted Neon database or live MSG91/OpenRouter provider was accessed.

The integrated test identities and jurisdictions are synthetic. This verification does not establish live provider delivery, frontend acceptance on physical devices, official employee jurisdiction assignments, or production deployment readiness. Administrator creation of staff/citizen accounts and grievance workflows are covered by their own feature specifications and tests.
