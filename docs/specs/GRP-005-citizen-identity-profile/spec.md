# GRP-005 / DEV-02 — Citizen identity and profile

Status: Owner-authorized local implementation; security/privacy/domain review, staff provisioning and complete acceptance remain pending | Tier: 3 | Owner and reviewers: project owner to designate

## Source and authority

The project owner approved the business scope, passwordless email and mobile OTP, and MSG91 as sole OTP provider in the GRP-005 authorization, 2026-12-12. This is not government policy, security/privacy approval or authority to process real citizens. Source: DEV-02 in `../../requirements/development-backlog.csv`, FR-001–008, BR-001/023, BQR-07/09/14, UC-01, D-01/D-22; BRD remains draft. GRP-004 / DEV-01 accepted; see its `verification.md`. Official submission and UAT-01 are later scope.

## Outcome and scope

- R-01: Unified passwordless entry via MSG91 email or mobile OTP. Initial phone regions India +91 and US +1; configurable expansion. Every new session requires OTP, not each request. No citizen password creation or recovery.
- R-02: From common sign-in, a new citizen starts registration, supplies first/last name, mobile, country, state, district, sub-district/mandal, local body, city/town, address line 1 and postal code, and verifies mobile ownership. Email and address line 2 are optional. Completion returns the citizen to common sign-in without creating an authenticated session. A separate login OTP creates the session and opens the citizen landing page. Login resolves an existing verified contact; it never implicitly registers a user. No automatic merge based on self-asserted contact. Concurrent registration must be safe.
- R-02a: Owner decision 2026-12-13: for a rural address, a village may satisfy the required settlement field and is displayed as a village; it is not reclassified as a city or town. Preserve its actual local-body relationship.
- R-03: Authenticated citizens view/update their own permitted basic profile and residence, persistently, without fictitious mandatory data. English and Telugu accessible web and mobile journeys use generated contracts.
- R-04: Link a new contact only to the currently authorized account after fresh proof of current account and new contact; uniqueness and transactions prevent reassignment or duplicate linking. Change/removal/recovery and lost or recycled numbers must follow approved security design; when proof is insufficient, fail closed and route to an approved recovery process, not an invented manual bypass.
- R-05: Account authentication, verified channel control and official government identity are separate. No OTP result grants official identity. Citizen text intake accepts a grievance only for a valid service-area record and preserves its original description; acceptance does not assert government identity, eligibility, priority or departmental responsibility. No UAT-01 success claim is made.
- R-06: Real MSG91 delivery and server verification, secure sessions, DB persistence, least-privilege and audit are application capabilities; isolated fakes only in tests. Missing config fails closed. No OTP, tokens, credentials or unnecessary citizen details in logs.
- R-07: Keep provider logic separate and preserve GRP-004. Every user requires mobile; staff require official organizational email as well, with both contacts verified independently. Officers, supervisors and administrators are provisioned only by authorized administrators; common sign-in resolves server-authorized roles without role self-selection. Geographic choices use validated, database-backed relationships. Privileged MFA policy, grievance functionality, real citizen data, hosted DB and production deployment require their respective approvals.
- R-07a: Owner decision 2026-12-13: application authorization roles for Administrator, Officer and Supervisor are distinct from the 17 seeded government designations and five legacy system roles. Do not map or overwrite either reference set. No user receives an application role from reference-data initialization.

## Acceptance criteria

Each criterion requires recorded actual evidence; PENDING until executed and reviewed. Mocks cannot satisfy AC-01–03 or AC-17–19.

1. AC-01: Real MSG91 email OTP authenticates an authorized synthetic test user in the approved dev environment, subject to approved policy.
2. AC-02: Real SMS to authorized +91 test number verifies and authenticates.
3. AC-03: Real SMS to authorized +1 US test number verifies and authenticates.
4. AC-04: New account creates without passwords or fabricated credentials.
5. AC-05: Returning verified contact resolves the same account.
6. AC-06: Verified email and phone securely link to one account.
7. AC-07: Unauthorized linking, duplicate-account races and takeover attempts are denied.
8. AC-08: Incorrect, expired, reused and excessive attempts cannot start sessions.
9. AC-09: Replayed or misbound provider results cannot start sessions.
10. AC-10: Rate limits and resend controls prevent uncontrolled requests.
11. AC-11: Profile/residence persists across sessions and service restart.
12. AC-12: Unauthenticated and invalid-session profile requests are rejected.
13. AC-13: Other citizens cannot read or change private profiles, including via manipulated identifiers.
14. AC-14: Contact change and recovery obey the approved security design.
15. AC-15: Logout invalidates the application session as designed.
16. AC-16: OTP authentication/contact status does not assert official identity.
17. AC-17: Real registration, authentication, profile and logout execute in supported web and mobile environments, with platform/device evidence.
18. AC-18: English and Telugu application journeys verified with accessibility review.
19. AC-19: Applicable MSG91 OTP communications verified in both languages.
20. AC-20: Loading, validation, accessibility and provider failure paths verified.
21. AC-21: Fresh Liquibase installation succeeds.
22. AC-22: Existing baseline upgrade succeeds on disposable PostgreSQL.
23. AC-23: Immutable baseline checksum unchanged.
24. AC-24: Existing data, relationships and applicable consumers preserved, supported by representative synthetic fixtures and compatibility tests.
25. AC-25: Integrity, least-privilege grants and applicable access policy verified, including direct DB denial tests.
26. AC-26: Migration failure and rollback or forward recovery evidence recorded.
27. AC-27: Secrets, OTPs, tokens and unnecessary profile details absent from logs and artifacts.
28. AC-28: Missing credentials/provider failures fail closed without bypass.
29. AC-29: GRP-004 regression checks pass; report actual platform checks.
30. AC-30: Contracts, requirements traceability, approved ADRs and generated shared context synchronized.
31. AC-31: Required domain, security, privacy, architecture and DB reviews recorded.
32. AC-32: Completed citizen registration creates no login session and returns to common sign-in; only a separate successful login challenge creates a session.
33. AC-33: Mobile is mandatory for all users; staff accounts require separately verified mobile and official email, are provisioned by an authorized administrator, and cannot self-select roles.
34. AC-34: Registration and profile editing use database-backed dependent geographic identifiers, reject inconsistent relationships, and preserve registered address independently from operational jurisdiction.

## Dependencies and definition of done

Approval of this revised spec, plan and proposed ADR; owner-selected dev environment, provider configuration, funded channels, approved test addresses/numbers and chargeable test authorization; security/privacy and domain approval of assurance, recovery, retention and processing; provider capability validation; available mobile execution environments. Preserve source statuses and record blocked checks. Done requires AC-01–34 evidence and required human reviews; no mocks in place of real-provider evidence. Production deployment and release authorization remain separate.
