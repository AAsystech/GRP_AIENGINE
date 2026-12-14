# GRP-005 tasks and handoff

Status: owner-authorized implementation in progress on `feature/GRP-005-citizen-identity-profile` across all three repositories. Preserve the owner's existing modified UI prototype. No commit, push, merge, hosted database change or deployment is authorized.

| Task | Status | Evidence / remaining work |
|---|---|---|
| T01 — Spec, security direction and reviewer assignment | Implementation authorized; required human reviews remain open. | Owner authorized local identity and application development. Reviewer sign-off and privacy/domain/security approval are not inferred. |
| T02 — Provider capability and security assessment | Partial. | MSG91 OTP is owner-reported working; provider error handling/configuration and synthetic tests exist. Per-country/channel capabilities, assurance and retained-data review remain open. |
| T03 — MSG91 configuration and charged tests | Owner reports setup and OTP test complete. | No MSG91 calls were made during this continuation. Keep all credentials server-side. |
| T04 — Database preflight/migration/security tests | Core migrations verified; residual test gaps remain. | Fresh install, repeat update, populated upgrade, baseline preservation, audit, privileges, geography and concurrent challenge tests passed on disposable PostgreSQL. Failure injection/forward recovery is not complete. |
| T05 — API identity/session/profile | Citizen flow implemented; verified staff login/role dashboard being integrated. | Separate app roles are owner-approved (2026-12-13) and are kept separate from government designations and legacy system roles. Synthetic DB verification is in progress. First-admin bootstrap and administrator provisioning remain. |
| T06 — UI and localization | Citizen web slice integrated; device/review work remains. | Sign-in, registration, profile, geography and grievance flows use generated API types; 7 Playwright tests and typecheck pass. Android/iOS devices and accessibility review remain. |
| T07 — Real-provider channel tests | Owner reports OTP delivery/verification working; detailed matrix not recorded. | Do not repeat chargeable requests without renewed authorization. No OTP was sent in this continuation. |
| T08 — Regression, contracts, docs and handoff | Partial, current results recorded. | Backend 52-test suite, UI 7-test suite, web build and shared-context check pass. `verify_docs.py` still flags unavailable historical source artifact; reviewers and overall acceptance remain open. |

## Current implementation slices

- GRP-005 citizen identity/profile and database-backed geography: local provider and synthetic integration evidence is in `verification.md`.
- GRP-006 citizen text grievance intake and history: see `../GRP-006-citizen-grievance-intake/`.
- App-role catalogs are distinct from the 17 government designations and five seeded system roles, per the owner's 2026-12-13 decision. Staff provisioning and bootstrap remain active work, as do the complete grievance lifecycle, voice and mobile device validation.
