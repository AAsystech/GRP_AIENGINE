# GRP-008 First Administrator Bootstrap

## Purpose

Provide an auditable, single-winner path to establish the first application administrator in local development, without seeding privileged users or treating legacy government designations as application roles.

## Requirements

- The API route is available only when `APP_ENV=development`, from a loopback peer, and with an allowed local browser origin.
- The caller must present an active citizen session. The database requires an active citizen account, independently verified SMS and email contacts, no existing staff profile, and a session issued within the last 15 minutes. Successful bootstrap changes the user type to `system_user`; it does not create a government staff profile or designation.
- A transaction-level advisory lock serializes competing promotion attempts. Exactly one active administrator can be established by this bootstrap function.
- User-type conversion, revocation of any citizen application grant, administrator role grant and their audit records commit atomically. Rejected bootstrap attempts are recorded as authentication failures without PII.
- Administrator application access requires an explicit active application-role grant and the configured permission set. The `system_user` type by itself grants no access and remains distinct from `emp_roles` and `sys_user_roles`.
- Successful setup routes to the authorized administrator workspace. No provider call is made by the bootstrap operation.

## Acceptance

- A fully verified, recently authenticated synthetic citizen can bootstrap once, remains represented as a `system_user` without a staff profile, and receives only the administrator permissions configured in the role catalog.
- The bootstrap session remains valid for the administrator workspace, and a later OTP sign-in resolves to the administrator landing route.
- Expired/ineligible sessions, untrusted origin, non-loopback caller and a second promotion cannot establish another administrator.
- Audit records are present for successful account/role mutations and rejected eligibility attempts.
- Fresh and populated local migrations remain repeatable and preserve legacy values.
