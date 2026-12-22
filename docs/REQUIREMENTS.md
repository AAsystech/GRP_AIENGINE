# FixZup — Product Requirements

Version: 1.2 — initial end-to-end product scope and local employee test sign-in

## 1. Purpose

FixZup enables citizens to report public-service issues naturally through text or voice and uses AI to identify the issue, resolve its location, determine the responsible government department and assign the grievance to an eligible government employee.

The first priority is a working, persistent end-to-end experience. Establish the minimum complete workflow before adding broader grievance-management features. Refine these requirements incrementally as the product evolves.

## 2. Initial scope

- Web and mobile citizen experiences, with English and Telugu support.
- Initial service focus: Andhra Pradesh and the available Panchayati Raj and Rural Development departments. Education and Health, Medical and Family Welfare are future expansions until authoritative reference data and eligible employees support them.
- Use the existing database-backed countries, geographic hierarchy, departments, designations and employee jurisdictions. Do not hardcode the application to one state or an invented set of officials.
- Preserve and adapt the existing passwordless identity and profile functionality to the consolidated database.
- Deliver the complete grievance journey from authenticated submission to a persisted, valid employee assignment and citizen-visible tracking.
- GRP_AIENGINE redevelopment must integrate with the approved GRP_DB schema. GRP_UI changes and end-to-end UI acceptance are a separate stage; the backend must expose the information needed for that integration.

## 3. Users and identity

### R-01 — Citizens

Citizens can register, verify their mobile number, sign in, maintain permitted profile information and view their own grievances. Email is optional at registration and must be verified before it is used for authentication. Registered addresses must use authoritative geographic relationships and may include a rural village without treating it as a city.

Use passwordless OTP authentication through MSG91 for approved mobile and email channels. Support India (+91) and US (+1) mobile regions; authentication coverage does not itself determine service eligibility. Registration or activation does not establish a login session; a separate successful login is required. Login must not silently create a new account or link identities. Preserve secure contact verification, session management, logout and account isolation. OTP proves control of a contact, not statutory citizenship.

### R-02 — Government employees and administrators

Use authorized government employee records and the initial administrator established by GRP_DB. Resolve account type, designation, department, jurisdiction and access from authoritative account information, not user-selected roles.

A personal phone number alone must not grant access to an official account. Administratively verified, eligible employees may receive assignments before their first interactive login. Assignment eligibility is distinct from login authorization. Preserve applicable approved administrative and profile capabilities; reconcile legacy identity flows with the consolidated data model without inventing official privileges. Exact official enrollment and login details are to be confirmed in the authentication and authorization design.

#### Local development employee sign-in

The project owner must be able to test the employee experience using the existing owner-created government employee directory accounts without access to their email inboxes or mobile phones. When explicitly enabled in the isolated local development environment, entering the official email of an approved seeded employee must allow direct sign-in without sending or verifying an OTP. Use the existing account and normal application session and authorization mechanisms; do not create a duplicate user, change verification records, or grant extra permissions.

This is a development-only test capability, disabled by default. Restrict it to loopback access, the designated local development database and the explicitly approved seeded employee identities. It must fail closed outside that environment and must not be available in hosted, shared, staging or production environments. Do not apply this exception to citizens, administrators, newly created accounts or arbitrary email addresses. Real official authentication remains separate. Audit the session as a development test sign-in, not verified email ownership. No MSG91 call is made for this test path.

## 4. Initial grievance workflow

### R-03 — Single submission

A signed-in citizen can describe an issue in natural language using text or a recorded audio message. Supporting evidence may be attached when supported. The citizen must not be required to enter a title, category, department, officer, priority, incident-location selection, GPS coordinates or AI clarification responses, or approve a transcription before submission.

The system may offer additional information or correction capabilities without making them mandatory for initial submission. The citizen's original submission is preserved.

### R-04 — Immediate durable registration

Accept a valid submission and persist a grievance with a unique reference before waiting for AI processing. An identical retry must return the existing reference instead of creating another grievance. Separate genuine submissions remain separate tickets even when they describe similar issues.

An unavailable provider, failed transcription or incomplete AI result must not cause an accepted grievance to disappear. Processing and assignment status must be truthful and recoverable.

For citizen audio, OpenRouter may choose its inference provider while requests require zero-data-retention and deny data collection. Do not switch models or claim transcription provider pinning. Verify available model provenance and reject reported mismatches; reasoning-provider fallback remains prohibited.

### R-05 — AI understanding

Understand the submitted text or transcribe the accepted audio. Identify the language, extract the actual issue, generate a useful title and summary, derive a category and, if useful, a subcategory, and identify location clues and uncertainty.

Categories are derived dynamically by AI; the initial workflow does not depend on a predefined category master, keyword-to-category mapping or category-to-department routing matrix. Preserve the distinction between the original submission and AI-derived information. Never invent facts or evidence.

### R-06 — AI-led location resolution

Resolve the incident location using AI reasoning and controlled searches of the authoritative geographic hierarchy. Do not limit the workflow to an exact-string database lookup of the original complaint or transcription.

The AI must be able to interpret spelling mistakes, pronunciation and transcription variations, transliteration between languages, abbreviations, alternate place names, landmarks and surrounding locality clues. Where needed, it generates alternate search terms, queries related geographic records, examines parent-child relationships, compares candidates and refines its search until a sufficiently supported match is found or the bounded search is exhausted.

Always prefer an incident location that is successfully resolved against authoritative records. If the incident location is missing, ambiguous, or cannot be found, use the citizen's registered geography as an explicitly identified routing assumption. Use the registered location only when incident resolution did not succeed.

The selected location and any officer jurisdiction must be validated against actual authoritative geographic records. Preserve the original grievance, source wording, location evidence, `registered_assumption` provenance and material uncertainty. Return an unresolved location only when neither incident nor registered geography can be established. No mandatory citizen clarification step is introduced in the initial submission flow.

### R-07 — AI-led department and employee selection

AI determines the likely responsible department and appropriate employee from the meaning of the grievance, resolved incident location and authoritative reference information.

Do not require a manually maintained category-to-department table, keyword routing rules, predefined issue-to-designation mappings or a hardcoded employee-selection matrix. The AI may search and compare actual departments, designations, geographic relationships and employee work jurisdictions using controlled tools, and reason about which eligible official is best suited to the issue. It may refine its searches when initial results are insufficient.

The AI must not invent departments, employees, reporting relationships, geographic units or authority. Deterministic application checks must verify that any recommended recipient exists and is eligible under the actual department, jurisdiction, active status, availability and applicable access constraints. These are integrity and authorization checks, not a predefined AI routing engine.

Persist the department recommendation separately from the assignment outcome. A valid recommendation may result in a real assignment only after the backend checks pass. Persist the actual employee, relevant department, designation, jurisdiction and assignment rationale. If no suitable verified recipient can be found, preserve the ticket and record a meaningful pending reason. Never report a fabricated or unsuccessful assignment as complete.

Do not invent fallback recipients, new hierarchy rules, fixed routing priorities or workload formulas. Any future operational policy of that kind requires owner approval.

### R-08 — Citizen tracking

The citizen can retrieve their own persisted grievance and view its reference, original submission or appropriate description, AI-derived title and summary, location where resolved, processing status, responsible department and assigned employee name and designation when an assignment exists.

If processing or assignment is pending or fails, show the actual state and an appropriate citizen-visible reason. Do not expose internal agent traces, restricted notes, private employee contact details or another user's grievance.

### R-09 — Minimum employee view

An authorized employee can retrieve grievances actually assigned to that employee. The backend returns the issue, appropriate location information and permitted supporting details needed to understand the assignment. Broader supervisor, transfer, resolution and task-management workflows are not prerequisites for this initial milestone.

### R-10 — Reliable processing

The grievance workflow must recover from application or worker restart and temporary provider errors. Retry or resumed execution must not create duplicate tickets or duplicate active assignments. Record processing outcomes and enough operational information to diagnose failure without exposing sensitive content.

## 5. Security and quality requirements

### R-11 — Trust boundaries

- Authenticate and authorize protected operations on the backend, including ticket retrieval and file access.
- Validate all AI-derived identifiers and protected state changes against authoritative data. AI reasoning does not grant permissions.
- Protect recordings, attachments, citizen information, credentials and sessions; do not leak sensitive content into logs or unauthorized responses.
- AI processing is an integral application capability for authenticated citizen grievances; submission does not require per-grievance external-AI consent. Preserve authentication, ownership checks, lease fencing, provider privacy restrictions, zero-data-retention and data minimization. If a compatible privacy route is unavailable, preserve the grievance with truthful pending status. Exclude credentials, session tokens, OTPs and unrelated personal information from provider requests.
- Do not invent government policy, official responsibilities, statutory deadlines or privileges.
- Maintain attributable audit information for sensitive operations and assignments.

### R-12 — Minimum quality

Provide a simple bilingual experience, durable persistence, understandable status, reliable retry and meaningful failure handling. Verify with representative synthetic English and Telugu text and audio, including imperfect location spelling or pronunciation. Do not claim untested provider, mobile-device or UI integration behavior as verified.

## 6. Initial end-to-end acceptance criteria

| ID | Expected outcome |
|---|---|
| AC-01 | An authorized citizen can register or sign in and submit a grievance without selecting a category, department or employee. |
| AC-02 | Text and voice use the same business submission flow; each accepted grievance receives a persisted reference before AI completion. |
| AC-03 | AI extracts a coherent issue, title, summary and dynamic category from representative English and Telugu inputs. |
| AC-04 | AI uses iterative searches and geographic context to resolve representative variations. A resolved incident location takes precedence; missing, ambiguous or unresolvable incident locations use validated registered geography with `registered_assumption` provenance, and location is unresolved only if neither can be established. |
| AC-05 | AI selects a suitable actual department and employee without a manually maintained routing matrix; the backend validates the recipient against real department and jurisdiction information before writing the assignment. |
| AC-06 | A citizen can retrieve the saved ticket, status, department and actual assignee name/designation; an authorized employee can retrieve their own assigned ticket. |
| AC-07 | Missing location evidence, unavailable recipients or provider failures produce truthful pending/review outcomes and do not fabricate results or lose accepted records. |
| AC-08 | Retries, concurrent submissions and worker restart do not duplicate tickets or active assignments. |
| AC-09 | Unauthorized account, ticket and attachment access is denied; external provider tests use permitted content and do not expose secrets. |
| AC-10 | Actual local database records demonstrate the complete successful flow; test evidence distinguishes mocked tests, real-provider tests, backend integration and later UI/device acceptance. |
| AC-11 | With local employee test sign-in explicitly enabled, an approved seeded employee can sign in using their official email without OTP and retrieve only their authorized assignments. With the mode disabled, outside the permitted local environment, or for an unapproved identity, direct sign-in is denied; ordinary citizen and administrator authentication remain unchanged. |

## 7. Future capabilities

These capabilities remain part of the broader product direction but are not required to complete the first end-to-end assignment milestone:

- Full employee and administrator management, supervisor dashboards and authorized reassignment.
- AI resolution planning, human plan approval, tasks, field investigations and supporting evidence workflows.
- Priority recommendations, daily reminders, working-day escalation and multi-department coordination.
- Citizen notifications, resolution reporting, citizen-confirmed closure and reopening.
- Governance analytics, reporting, work orders, vendors, additional channels, wider geographic rollout and integration with existing government systems.

Future capabilities require owner approval and defined requirements before implementation. No fixed official SLA is established, and AI cannot authorize expenditure or statutory decisions. Detailed retention, official identity assurance and operational authority policies require approval.

## 8. Requirements maintenance

This document defines the current product requirements. Implement the initial scope and acceptance criteria; do not implement future capabilities until authorized. Update this document when the product owner approves new or revised behavior. Technical design belongs in `ARCHITECTURE.md`; implementation status and future priorities belong in `BACKLOG.md`.
