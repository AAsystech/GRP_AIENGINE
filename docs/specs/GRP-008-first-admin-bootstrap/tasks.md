# GRP-008 implementation tasks

| ID | Task | Status | Evidence |
|---|---|---|---|
| T-01 | Add one-time database bootstrap with transaction locking, verified-contact/session checks, system-user classification and audit | Complete | `GRP_DB/changelog/first-admin-system-user.sql`; synthetic integrated citizen-flow checks |
| T-02 | Add loopback-only development API endpoint requiring a current citizen session | Complete | `grp_app/main.py`; authorization and bootstrap-flow checks |
| T-03 | Add localized UI route and citizen profile link for localhost development | Complete | `GRP_UI/app/admin-bootstrap.tsx`, `app/citizen.tsx` |
| T-04 | Verify fresh initialization, populated upgrade, integrated DB flow and repeat migration | Complete | Fresh and populated disposable runs passed; backend suite 95 passed; Liquibase repeat update had zero changes |
| T-05 | Apply the verified changeset to persistent local `grp_dev` with the repository command | Complete | Guarded local reset and `scripts/local-db.ps1 -Action migrate` succeeded; backup retained and verified |
