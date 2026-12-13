# Proposed ADR-006 amendment — citizen OTP and sessions

Status: PROPOSED, not approved or effective | Tier 3 | Approval: project owner, architecture and security reviewers pending

ADR-006 currently approves an OIDC integration direction, scoped authorization and RLS defense-in-depth. MSG91 is selected only as OTP provider; its widget documentation establishes an OTP verification API, not an OIDC issuer. Therefore directly establishing citizen application sessions after MSG91 OTP is a material exception to OIDC and cannot proceed without explicit approval. Officer/admin identity direction and existing controls are not changed.

## Proposed decision

Permit a narrowly scoped citizen authentication exception: MSG91 widget server APIs prove control of a contact; FastAPI resolves an internal citizen and issues opaque revocable application sessions using vetted libraries, a cryptographically secure system RNG, and server-side hashed session identifiers. Use existing PostgreSQL for durable session/challenge state and atomic consumption; no new identity service or custom OTP generator. This is a custom application session lifecycle, requires security review and is not an OIDC implementation. Future OIDC remains possible through a distinct adapter and stable internal identity; no claim of protocol compatibility is made.

Web: Secure HttpOnly SameSite cookie, CSRF protection and exact-origin checks; trusted TLS and controlled proxy. Mobile: secure OS credential storage, TLS and bearer transport; short-lived session with approved rotation/revocation and logout. Final cookie domains, lifetimes, rotation and native storage behavior require threat review. No insecure localStorage. Web and mobile use same server authorization.

## Alternatives and trade-offs

1. Preserve mandatory OIDC: deploy an OIDC identity provider capable of a supported MSG91 OTP integration. This reduces bespoke session responsibilities and aligns with ADR-006 but introduces identity operations, configuration, infrastructure and integration cost; the actual MSG91 extension, Telugu support and maintained version are unverified.
2. Proposed bounded first-party sessions: fewer services, direct widget integration, durable stable identity and explicit revocation; increases responsibility for sessions, account recovery, assurance, monitoring, scaling and future interoperability. Existing FastAPI and MSG91 do not themselves supply an OIDC issuer. Use maintained security components; do not invent cryptography.
3. Treat MSG91 verification token as an app session: rejected; its verification semantics and lifecycle are provider-specific and do not establish GRP authorization or revocation.

## Conditions before approval and use

Security review of the challenge binding, provider semantics, sessions, CSRF, recovery, rate limits and operational controls; domain decision on allowed assurance; privacy review; provider evidence and real-provider tests. If OIDC remains mandatory, select and authorize an appropriate maintained OIDC component instead. Email OTP and SMS OTP are not MFA or official identity proof. NIST SP 800-63B-4 disallows email for out-of-band authentication and restricts PSTN; NIST applicability to GRP is not established and no conformance is claimed. See https://pages.nist.gov/800-63-4/sp800-63b.html.

If approved, record the final decision as a new canonical ADR superseding or qualifying ADR-006, update shared context and verification tooling as appropriate. This draft does not amend ADR-006 or assert approval.
