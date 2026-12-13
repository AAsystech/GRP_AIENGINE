# Database impact and proposed migration review

Status: draft; no migration created or executed. Owner: GRP_DB. Canonical baseline `GRP_DB/baseline/schema.sql` remains immutable. Hosted Neon contents, compatibility and grants are unverified; no hosted access authorized.

## Findings from baseline

`grp.users` has bigint user_id referenced by tickets, assignments, comments, roles, org map and other tables. It requires email, password_hash, first_name, last_name, address_line1, city, state, postal_code, sub_district, district, local_body and country_id; phone optional; generic is_verified default false. Email and phone indexes are non-unique. countries has country_code, phone_code, active and service-country flags; do not assume reference contents. user_type and role structures exist and officer/admin consumers may rely on old constraints. Current local grp_app grants are read-only. `is_verified` has no established official-identity semantics.

## Candidate design — not final DDL

Preserve user_id and relationships; evaluate incremental relaxation of citizen-inapplicable NOT NULL fields without weakening officer-specific validation, and enforce type-specific rules where justified. Account can exist before profile completion; missing information stays NULL, not fabricated. Profile completion and legacy-user semantics require a documented invariant. Do not copy passwords or remove existing password data. Preserve legacy fields/interfaces until compatibility is reviewed.

Introduce a justified authoritative contact association linked to the existing user ID with channel, normalized contact, verification state/time and unique active normalized contact per channel. This is a contact relationship, not a duplicate citizen table. Design how old users.email/phone remain synchronized or become a documented compatible projection; do not maintain conflicting dual sources. Confirm email normalization with security/domain review (do not assume local-part case folding); phone normalization uses validated E.164 and country-code ambiguity handling. Preflight duplicates, legacy verification, foreign keys, user type and shared country data; no automatic account claiming based solely on legacy unverified values.

Separate official identity status/evidence from authentication and contact verification; default unknown/unverified, no policy assertion. Persist bounded challenge, throttle and opaque session state only where needed for durable security; store session-token digests, not raw secrets. Define indexes, uniqueness, expiry, state transitions, atomic consume, transaction isolation and audit metadata. Review whether RLS is effective under pooled shared roles and session context; ensure grants, ownership, transaction-local identity and resets cannot bypass it. RLS supplements API authorization.

## Migration and recovery

Design additive/compatible Liquibase changes with preconditions, duplicate and orphan detection, forward-safe constraints and minimal grants. Exercise fresh baseline plus migrations, upgrade from a populated synthetic baseline, repeat update, constraint violations and concurrent linking; verify original relations and GRP-004 reads. Inject migration failures and prove transaction behavior and ledger integrity. Document owner-reviewed backfill and compatibility before any existing-account activation. Liquibase rollback may not reverse data updates safely: define when schema rollback is safe versus forward repair or verified backup restore, and rehearse on disposable copies. Hosted schema, data inspection, backups and deployment require separate authorization.
