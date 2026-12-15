# Security and privacy context

**Status:** Security/privacy approval pending. This document records engineering constraints, not government authorization or a completed threat assessment.

- No production access, credentials, real citizen records or sensitive source data in development context. Use clearly labeled synthetic examples.
- Citizen identity/contact, grievance contents, medical/student details, attachments and internal comments need access controls and disclosure rules approved by government stakeholders.
- Enforce least privilege and jurisdiction/departments on every protected operation. AI instructions are not a security boundary.
- Treat user submissions, attachments and retrieved text as untrusted. Do not let prompt content override system policy or grant tools permissions.
- Keep AI recommendations separate from authorized human decisions. Log decision provenance without copying sensitive content into telemetry.
- Do not expose public object links or secrets. No provider/model/cloud may receive data before approval of processing, residency, retention and security terms.
- The local setting `OPENROUTER_GRIEVANCE_APPROVAL_REFERENCE=LOCAL-SYNTHETIC-TEST` permits synthetic local tests only. It must not enable citizen intake, transcript, audio, profile or grievance text to reach OpenRouter. The development smoke endpoint accepts no caller-supplied content and is loopback-only. Runtime status reports `synthetic_only`.
- Owner-authorized legacy exports are Git-ignored and may be reconciled only by the local GRP_DB workflow. Their contents stay in the local database and are not provider-test fixtures. The import mapping table is inaccessible to `grp_app`; imported accounts remain pending, inactive and unverified with no application grants or staff eligibility.
- Retention, legal hold, audit access, redaction, consent/notice, safeguarding and incident procedures are unresolved and must be authorized.
- Review dependencies, vulnerability controls, identity/MFA, encryption, backups and operational access in later approved engineering work.

Open authority decisions are tracked in `docs/requirements/open-decisions.md` and ADR-006, ADR-010, ADR-012. No security or privacy approval is implied.
