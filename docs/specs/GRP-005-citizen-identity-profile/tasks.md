# GRP-005 tasks and handoff

Status: planning only; implementation NOT authorized. Each later task requires actual command, result, artifact and reviewer recorded in verification.md. Branch `feature/GRP-005-citizen-identity-profile` in all repos.

- [ ] T01 — Owner approves spec/plan and proposed ADR exception or chooses a compatible OIDC design; assign architecture/security/privacy/domain/DB reviewers. Depends: none. Proof: approval record.
- [ ] T02 — Provider capability assessment and security decision: identifier binding, single use, cooldown, limits, locale, delivery, assurance and threat model. Depends: T01 for implementation; proof: provider evidence and signed reviews.
- [ ] T03 — Owner configures MSG91 and authorizes chargeable tests; owner does not share secrets. Depends: account and funding. Proof: owner confirmation, no secret values.
- [ ] T04 — DB preflight/design and write migration tests before compatible Liquibase work; depends T01/T02; proof: fresh, upgrade, race, permission, failure and recovery results; AC-21–26.
- [ ] T05 — Write auth/session security tests then implement approved provider adapter, state machine and profile authorization; depends T01/T02/T04; proof: AC-04–16, 27–28.
- [ ] T06 — Write UI tests and implement web/mobile/localization using generated contracts; depends T05; proof: AC-17–20.
- [ ] T07 — Owner-approved real-provider email, +91 and +1 tests with synthetic identities and supported web/mobile execution; depends T03/T05/T06. Proof: AC-01–03, 17–19.
- [ ] T08 — GRP-004 regression, contract/context synchronization, actual evidence, review and remaining risks; depends T04–T07. Proof: AC-29–31.

Session handoff: planning branch work only; no feature code, migrations, dependencies, hosted DB, provider accounts, OTP messages, commits, pushes or merges. See verification.md for planning checks and blocked/not-run items.
