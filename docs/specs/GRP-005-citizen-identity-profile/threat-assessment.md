# Threat and impact assessment

Status: proposed; security/privacy/domain approval pending. Synthetic development data only until explicitly authorized. Reference: https://pages.nist.gov/800-63-4/sp800-63b.html; applicability to GRP not established. Email OTP is not NIST out-of-band authentication; SMS is restricted. Neither is MFA, phishing-resistant, or proof of official identity. Owner-approved channels still require an authorized assurance decision for intended citizen capabilities.

| Threat | Required design / verification |
|---|---|
| Guessing, replay, expired code | Provider generates and verifies OTP; local bound challenge expires, single-use atomic consume, aggregate failed attempts across resends; test wrong/expired/replayed/concurrent requests. Validate actual provider behavior. |
| Result substitution or replay | Store server-generated transaction and provider reqId; server-to-server verify, compare identifier and purpose, bind transaction/account, consume once. Provider verifyAccessToken may be single use; confirm actual semantics, handle uncertainty closed. |
| Flooding, enumeration, cost abuse | Generic responses, quotas at contact/IP/account/device/global levels, resend cooldown, concurrency and spend alert/cap; protect canonicalized identifiers via keyed digests where useful. MSG91 widget API documentation says captcha/invisible OTP unsupported; additional approved bot defense needed, not a claim that provider captcha protects the API. No silent verification bypass. |
| SIM swap, recycled phone, compromised mailbox | Fresh proof for sensitive contact modifications; step-up and out-of-band notice per approved policy; never auto-link by asserted contact. Single contact OTP cannot distinguish recycled number; review risk, recovery, revocation and stronger future factors. |
| Lost contacts and false support recovery | Only offer recovery supported by approved identity evidence and operational controls; otherwise fail closed. No auto-reassignment or fabricated official verification. |
| Fixation, theft, CSRF, XSS | Rotate on authentication and sensitive transitions; opaque random tokens stored as hashes, TLS, Secure HttpOnly SameSite cookies, CSRF/origin enforcement, mobile OS secure storage, bounded session lifecycle and server revocation. Avoid URL tokens and browser localStorage. |
| Other-account access, linking race | Server derives account from session; row ownership in every operation; unique contact and atomic writes; test simultaneous links, manipulated IDs and direct DB privileges. RLS is supplemental. |
| Provider/network ambiguity | Strict response validation, outbound TLS, explicit timeouts; never trust client-only claims, do not retry ambiguous verify or chargeable send; fail closed and require fresh challenge. Review provider token semantics and log redaction. |
| Provider breach, residency, logs | Owner reviews processing, retention, data residency, contractual and government suitability. Minimize provider/contact data, restrict access, redact logs, avoid secrets/OTP/token telemetry; define retention only after approval. |
| Configuration and dependencies | Secrets only backend env, ignore actual .env, validate required values, no mock fallback; dependency and library security review; separation of test doubles. |
| Migration / pooling | Preflight duplicates and constraints; no unverified legacy linking; least-privilege per role, test pooling context reset, migration rollback/forward recovery and preserved foreign keys. |

Approval gates: architecture exception, security assurance and parameter values, privacy and data handling, current-account step-up, change/recovery and incident response, bot/spend controls, and provider evidence. Numeric values are proposals in plan, not approved policies.
