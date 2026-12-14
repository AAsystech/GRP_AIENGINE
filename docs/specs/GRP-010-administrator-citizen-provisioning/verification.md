# GRP-010 verification

Status: implemented and locally verified. GRP-010 is applied to the persistent local `grp_dev` database.

Verification evidence:

- Backend targeted suite: `python -m pytest -q tests/test_api.py tests/test_challenge_crypto.py tests/test_identity_ai_contracts.py tests/test_providers.py tests/test_workflow.py` passed (61 tests).
- UI: `npm run api:generate` and `npm run typecheck` passed. The full Playwright suite passed (12 browser tests, serialized), covering dependent location selection, pending admin creation without an OTP send, citizen mobile activation and a distinct login, plus the existing identity, staff, bootstrap and grievance pages. Four-worker execution exposed Expo's shared-renderer race; Playwright now defaults to one worker.
- Disposable fresh PostgreSQL: all 21 Liquibase changesets applied; Liquibase validation passed; repeat update reported zero changesets; reference content and geography API checks passed; synthetic citizen, first-admin, staff and grievance flow passed.
- Populated upgrade: 18 later changesets applied over the GRP-004 baseline containing a synthetic legacy user. The original legacy values and unclaimed-contact state were preserved; concurrent challenge claim produced exactly one winner.
- Persistent local `grp_dev`: `scripts/local-db.ps1 -Action migrate` made a verified local backup and applied GRP-010. `scripts/local-db.ps1 -Action verify` passed.
- Running API returned `/health/ready` = ready/database ready and `/api/v1/runtime/status` = API/database ready, Liquibase tracking and workflow ready.
- No live MSG91 or OpenRouter calls were made. Browser and integrated identity tests use intercepted or synthetic provider responses.

The first whole-repository pytest run encountered Windows temporary-directory permission errors in the `tests/scripts` documentation helper fixtures. The focused backend application suite above passed. Further backlog items remain, including citizen contact/profile administration, department and jurisdiction administration, and complete officer/supervisor grievance lifecycle actions.
