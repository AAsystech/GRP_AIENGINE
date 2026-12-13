# GRP-005 technical plan

Status: DRAFT — spec, security review and ADR exception pending | Tier 3 | No implementation authorized

## Architecture and lifecycle

UI obtains a GRP challenge for a canonicalized email or E.164 +91/+1 phone and a purpose (login, link, change). Backend applies independent rate/abuse controls and calls MSG91 widget send with widgetId and backend authkey. It keeps provider reqId server-side, tied to a random challenge handle, contact, purpose, initiating browser/device transaction and, for linking, authenticated account and recent authentication. UI sends OTP over TLS to backend. Backend calls widget verifyOtp, then verifyAccessToken with privileged authkey, requires explicit provider success and compares the returned normalized identifier to the stored contact. Never accept client claims or treat HTTP 200 alone as success. Atomically consume challenge, ensure provider evidence cannot be reused, resolve contact/account or link, then issue/rotate session in a transaction. This flow requires evidence that provider responses and expiry/single-use semantics suffice for secure binding; fail closed if not.

An in-flight verification state is acquired atomically; duplicate submissions cannot call a consumed challenge concurrently. Ambiguous timeout after provider verify or access-token consume is a terminal uncertain state: do not retry verification or create session; require a fresh challenge. No automatic send retry after ambiguous timeout (could incur duplicate charge). Challenge and session data are not logged. Session creation cannot be atomic with MSG91: define idempotent local state transitions; a consumed external result followed by DB failure requires a new challenge. Resend does not reset consecutive failed attempts. Deny or generic response on account collisions and conflict; never disclose account existence.

Citizen registration collects the mandatory profile and dependent geographic identifiers before verifying mobile ownership. The registration transaction consumes a purpose-bound verified challenge and creates the citizen account without a session; the client returns to common sign-in, where a new login challenge is required. Staff profiles are provisioned by authorized administrators, with mobile and official email verified independently. No public staff registration or role selection is permitted. Later contact linking requires an active account, recent step-up via an existing trusted contact, and proof of the new contact; atomic unique constraints reject already-linked contacts without account enumeration. Recycled numbers remain a residual account-takeover risk even if current OTP succeeds. Lost-all-contact recovery remains unavailable until an authorized security/domain recovery policy and operational workflow exists; no impersonation, fake support bypass or automatic reassignment. Contact removal must not strand an account without approved recovery. No user-supplied verified flags.

## Repository ownership and interfaces

- AIENGINE: FastAPI provider adapter, settings, auth/session transaction service, authorization dependencies, profile APIs, privacy-conscious audit and OpenAPI. No LLM/LangGraph in authorization.
- UI: Expo login, OTP, contact, profile, localization and sign-out; generated API client. Server-issued challenge and session only; platform-specific secure storage. Web CSRF/origin validation and mobile TLS.
- DB: Liquibase-only schema, constraints, grants and access policy; immutable baseline, migration preconditions and recovery. DB design: `database-impact.md`. Keep secrets in owning repo env (owner populates actual file), no credentials in source or messages.

## API design (proposed, version and schemas to finalize before code)

`POST /api/v1/auth/challenges` {channel, contact, purpose, language}; returns opaque challenge and generic status. `POST .../{challenge}/resend`; `POST .../{challenge}/verify` {code} creates session only for login; link requires authenticated session and transaction binding. `POST /api/v1/auth/logout`; `GET/PATCH /api/v1/me`; `GET /api/v1/me/contacts`; authenticated contact link/change/removal endpoints with challenge ownership. Responses use stable non-enumerating errors, no provider secrets, OTPs or internal tokens. Server validates inputs, purpose, state and profile ownership; document request/response/error schema and CSRF before implementation. No official submission.

## Parameter proposal — not approved policy

For initial security review, propose OTP minimum 6 digits, GRP transaction lifetime at most 10 minutes even if provider lifetime is longer, one successful use, cumulative per-contact attempt limit across resends, and distributed per-IP/contact/device/account velocity and global spending caps. Exact thresholds/cooldowns, bot defense, session idle/absolute TTL and rotation are review-gated; defaults must not become production policy by accident. NIST 800-63B-4 sets 6 digits and 10 minutes for its out-of-band requirements, but email authentication is not NIST-conformant and SMS is restricted; applicability and citizen assurance need authorized review. MSG91 documentation describes a widget minimum 15-minute expiration; an independent shorter GRP transaction timeout may constrain use but provider behavior must be proven. It does not alter provider OTP expiry.

## Delivery sequence

1. Obtain explicit spec/plan/ADR, assurance and privacy/security review. Confirm provider binding, widget language/expiry and support questions before dependent design.
2. Document and review migration and threat model; define AC-linked tests before code. Establish provider account configuration and consent for chargeable tests separately.
3. Implement DB migration/access and synthetic compatibility tests; provider adapter and security primitives; client flows; generated API contract. Keep all changes inside owning repositories.
4. Run automated suites, actual browser/mobile tests and real provider end-to-end tests only after owner config and specific authorization. Capture commands/results and remaining blockers.
5. Human reviewers decide acceptance; no production, real citizen data, hosted migration, commit, push or merge under current authorization.

## Failure and recovery

Provider denial, malformed response, unavailability, config failure, persistence failure, rate-limit exhaustion or unknown verification state returns safe generic errors, no auth success. Document operational alerts without private data. Migration must have preflight, backup/restore and compatible forward repair; no irreversible schema action without explicit authorization. Existing data collision remediation requires human-reviewed plan, not silent merge or deletion.
