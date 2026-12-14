# GRP-009 implementation tasks

| ID | Task | Status | Evidence |
|---|---|---|---|
| T-01 | Add database staff provisioning, role/department/jurisdiction binding and activation gates | Complete | `GRP_DB/changelog/administrator-staff-provisioning.sql` |
| T-02 | Add API permission checks, pending staff OTP challenge and verification endpoints | Implemented | `grp_app/main.py`, `grp_app/citizen_identity.py` |
| T-03 | Add English/Telugu admin provisioning and staff enrollment pages | Implemented | `GRP_UI/app/admin-staff.tsx`, `app/staff-enroll.tsx` |
| T-04 | Verify integrated synthetic lifecycle, security, audit and upgrades | Complete | Fresh/repeat, populated upgrade, synthetic integration, 52 backend tests and 2 browser tests in `verification.md` |
| T-05 | Apply verified migration to persistent local `grp_dev` | Complete | `GRP_DB/scripts/local-db.ps1 -Action migrate` and `-Action verify`; local backup verified |
