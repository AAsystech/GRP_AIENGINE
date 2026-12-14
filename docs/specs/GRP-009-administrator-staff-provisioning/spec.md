# GRP-009 Administrator Staff Provisioning

## Purpose

Let an authorized administrator create officer and supervisor accounts with a government designation, department and jurisdiction. Provisioned identities remain unable to sign in until they prove control of both their mobile and official email independently.

## Requirements

- Only an active application administrator with `STAFF_PROVISION` may read designation/department options or create staff accounts.
- Government designations from `emp_roles` remain distinct from application roles (`OFFICER`, `SUPERVISOR`). No administrator-created account may be assigned `ADMINISTRATOR` through this flow.
- A new staff account, contacts, employment profile, department membership, jurisdiction associations and application-role grant are recorded atomically and audited. Contact values are normalized and unique; conflicts do not overwrite existing records.
- New users, staff profiles and contacts remain pending/unverified. Creation itself sends no OTP. The staff member requests and enters separate OTPs for mobile and official email.
- Successful verification of one contact does not activate the account. The account and employment profile become active only after both distinct contacts are verified. No login session is issued by enrollment; staff sign in separately with a fresh OTP.
- Staff verification challenges are purpose-bound, expiring, rate-limited, one-use, and tied to the pending account/contact. Unknown contacts receive a generic response and no OTP.
- The UI provides English and Telugu provisioning and verification pages, and server authorization remains authoritative.

## Acceptance

- Synthetic DB flow proves administrator role enforcement, no OTP sent during creation, contact uniqueness, pending-state login denial, independent verification, activation only after both verifications, role-based login landing and audit records.
- Fresh/repeat and populated Liquibase upgrades pass without implicit user role grants or changes to legacy values.
- Browser tests verify the administrator form and staff verification flow with intercepted synthetic responses.
