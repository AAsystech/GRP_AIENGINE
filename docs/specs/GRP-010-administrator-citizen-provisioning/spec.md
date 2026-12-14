# GRP-010 Administrator Citizen Provisioning

## Purpose

Allow an authorized administrator to create a pending citizen account with the required personal profile and address. Account creation must not send an OTP or create an authentication session. The citizen activates the account by proving control of the registered mobile number, then signs in using the separate OTP login workflow.

## Acceptance criteria

- Only an active application administrator with `CITIZEN_PROVISION` may create a citizen account.
- The account includes required name, international mobile number, service country, state, district, subdistrict, local body, city or rural village, address line, postal code and language. Email is optional.
- Contact collisions are rejected; no legacy user or contact is implicitly claimed.
- User, contact and address creation is atomic and transactionally audited.
- Provisioning does not call MSG91 and creates no session. The citizen explicitly requests an SMS OTP from the public enrollment screen.
- Only the bound `CITIZEN_VERIFY` SMS challenge can activate the pending citizen. Activation issues no session.
- A later, separate login challenge may issue a session. The saved profile and address remain available through authenticated profile APIs.
- Public responses do not reveal whether a mobile number belongs to a pending account. Sensitive inputs are never echoed or logged.
- English and Telugu screens use the database-backed dependent geography picker.

## API and data changes

- `POST /api/v1/admin/citizens`
- `POST /api/v1/identity/provisioned-citizen/challenges`
- `POST /api/v1/identity/provisioned-citizen/verify`
- Liquibase changeset `GRP-010-administrator-citizen-provisioning-2026-12-13` adds narrowly scoped security-definer functions and the challenge purpose.

## Security and integrity

The database function validates the current application actor and permission. Existing owner reference rows and geographical foreign keys remain authoritative. The challenge uses the existing encrypted provider request handle, contact HMAC, request binding, expiration, rate limit, provider verification and audit controls. No direct table privilege is added to the runtime role.
