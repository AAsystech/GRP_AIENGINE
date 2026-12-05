# Security and privacy context

**Status:** Security/privacy approval pending. This document records engineering constraints, not government authorization or a completed threat assessment.

- No production access, credentials, real citizen records or sensitive source data in development context. Use clearly labeled synthetic examples.
- Citizen identity/contact, grievance contents, medical/student details, attachments and internal comments need access controls and disclosure rules approved by government stakeholders.
- Enforce least privilege and jurisdiction/departments on every protected operation. AI instructions are not a security boundary.
- Treat user submissions, attachments and retrieved text as untrusted. Do not let prompt content override system policy or grant tools permissions.
- Keep AI recommendations separate from authorized human decisions. Log decision provenance without copying sensitive content into telemetry.
- Do not expose public object links or secrets. No provider/model/cloud may receive data before approval of processing, residency, retention and security terms.
- Retention, legal hold, audit access, redaction, consent/notice, safeguarding and incident procedures are unresolved and must be authorized.
- Review dependencies, vulnerability controls, identity/MFA, encryption, backups and operational access in later approved engineering work.

Open authority decisions are tracked in `docs/requirements/open-decisions.md` and ADR-006, ADR-010, ADR-012. No security or privacy approval is implied.
