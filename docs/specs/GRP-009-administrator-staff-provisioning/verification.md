# GRP-009 verification

Status: implemented and locally verified. GRP-009 is applied to persistent local `grp_dev`.

Implemented:

- Role-gated backend options and provisioning APIs plus pending staff contact challenge/verification endpoints.
- A Liquibase migration for atomic, audited staff provisioning, separate application role and government designation, and challenge purpose support.
- Security-definer activation that consumes a verified challenge and activates staff only after both mobile and email are verified.
- English/Telugu UI for creating an officer/supervisor and for separately verifying mobile/email. Account creation itself does not send OTPs.
- Synthetic browser scenario for pending account creation, no OTP at creation, then two separate contact proofs.

Verification evidence:

- Fresh disposable DB: all 20 changesets applied; Liquibase validation passed; repeat update had no changes. Reference record counts, field reconciliation and geography API checks passed.
- Synthetic integrated PostgreSQL flow passed administrator-only option access; pending officer creation with role/designation/department/jurisdiction; no OTP during creation; denial of sign-in after only mobile verification; email verification then activated the account; role-directed officer login and dashboard; safe validation errors; and transactional audit assertions.
- Populated upgrade passed: 17 later changesets over the three-change baseline, preserving synthetic legacy values and creating no implicit role grants. Concurrent challenge claim had exactly one winner.
- Persistent local `grp_dev`: the existing `scripts/local-db.ps1 -Action migrate` command verified a backup and applied GRP-009. `-Action verify` passed. The DB records 20 changesets; `grp_app` has no direct employment-status update privilege and can execute the approved provisioning/activation functions.
- Backend targeted regressions: 52 passed. UI typecheck passed. The synthetic Playwright administrator/staff provisioning and two-contact verification flow passed (1 test); the first-admin bootstrap browser test passed (1 test).
- Local API health and runtime checks returned ready/tracking and configured OpenRouter. The unauthenticated provisioning route returned a safe 422 for an empty invalid request. No MSG91 or OpenRouter requests were made in GRP-009 verification.

Follow-on status: administrator-created citizens are implemented and verified under GRP-010. Department/jurisdiction administration and full officer/supervisor grievance actions remain in the approved backlog.
