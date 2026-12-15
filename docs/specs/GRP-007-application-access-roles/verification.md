# GRP-007 implementation verification

Status: separate role architecture and role-aware workspace implemented and locally verified. Secure local first-administrator bootstrap is implemented under GRP-008; officer/supervisor provisioning and separate contact verification are implemented under GRP-009; administrator citizen provisioning and citizen activation are implemented under GRP-010. Full grievance staff workflow remains incomplete.

## Implemented

- Added separate `ADMINISTRATOR`, `OFFICER` and `SUPERVISOR` roles plus explicit portal/provisioning permissions. No app role is granted by migrations.
- Added authenticated application-access resolution and staff login eligibility that requires active staff status and independently verified mobile and email.
- Added security-definer staff dashboard and assignment-scoped queue functions, with execute-only application access and a column-limited staff-status read grant.
- Added role-directed login routing and a localized Expo staff dashboard connected to the API.
- Added synthetic DB integration coverage for citizen access denial, staff OTP login, role/permission resolution, active department display and empty assigned queue.
- Added GRP-008 one-time local bootstrap that promotes only the active citizen on a fresh, independently verified mobile-and-email session, and grants only `ADMINISTRATOR` in the application role system.

## Verification evidence

- Disposable fresh Liquibase: all 20 changesets applied; `validate` passed; repeat update ran zero changesets. Approved seed counts, geography API, application-role catalog/permission counts, direct table denial and column-level staff-state access passed.
- Disposable integrated database flow: synthetic citizen registration, separate login, profile, email verification, first-admin bootstrap, admin access and dashboard, and synthetic staff mobile+email login passed. Bootstrap was denied for an untrusted origin and remote peer, and duplicate promotion was denied. Staff login returned the server-selected `OFFICER` landing; the API returned the role, scoped department and empty work queue. Identity and audit integrity probes passed.
- Populated upgrade: synthetic legacy user values were preserved, no contacts/addresses were inferred, no user role was granted, and concurrent OTP challenge claim yielded exactly one winner. GRP-008's new bootstrap function did not seed an administrator.
- Persistent local `grp_dev`: `scripts/local-db.ps1 -Action migrate` verified a local backup and applied GRP-008 after GRP-007. `scripts/local-db.ps1 -Action verify` passed. Local API reports `api=ready`, `database=ready`, `liquibase=tracking`.
- Backend regressions: targeted `pytest` suite passed (52 tests). UI typecheck passed; web export listed 10 routes including `/staff` and `/admin-bootstrap`. The synthetic bootstrap browser test passed.
- Browser checks: 5 citizen/geography/grievance/staff tests passed against the static export, and all 4 development-only demo tests passed against Expo Metro. Together these cover 9 distinct browser tests across their supported runtime modes. All provider responses in browser tests are synthetic.
- One owner-authorized synthetic OpenRouter request returned valid structured LangGraph output with account-default routing. No MSG91 call was made in this continuation.
- `scripts/sync_context.py --check` passed for all 25 mirrored files. UAT-01–25 retain the unavailable historical source as an explicit marker; the verifier no longer depends on `GRP_foundation_review/traceability.csv`, and no replacement was fabricated.

## Outstanding

- Administrator-controlled citizen provisioning and staff lifecycle changes after account activation.
- Live-device staff OTP verification checks with authorized recipients.
- Full staff case lifecycle, supervisor review actions, mobile accessibility review and human security/domain reviews.
