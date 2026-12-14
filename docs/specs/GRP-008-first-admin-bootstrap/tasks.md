# GRP-008 implementation tasks

| ID | Task | Status | Evidence |
|---|---|---|---|
| T-01 | Add one-time database bootstrap with transaction locking, verified-contact/session checks and audit | Complete | `GRP_DB/changelog/first-admin-bootstrap.sql`, `scripts/test-citizen-flow.py` |
| T-02 | Add loopback-only development API endpoint requiring a current citizen session | Implemented | `grp_app/main.py` |
| T-03 | Add localized UI route and citizen profile link for localhost development | Implemented | `GRP_UI/app/admin-bootstrap.tsx`, `app/citizen.tsx` |
| T-04 | Verify fresh initialization, populated upgrade, integrated DB flow and repeat migration | Complete | 19-change fresh/repeat validation, populated upgrade, synthetic identity/bootstrap flow, and regression results in `verification.md` |
| T-05 | Apply the verified changeset to persistent local `grp_dev` with the repository command | Complete | `GRP_DB/scripts/local-db.ps1 -Action migrate` and `-Action verify`; local backup verified |
