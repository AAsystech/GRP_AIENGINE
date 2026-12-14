# GRP-006 / DEV-05 and DEV-07 — Citizen text grievance intake

Status: owner-directed local implementation, 2026-12-13. Business eligibility, privacy/security, UAT and government review remain separate and pending where recorded in the requirements register.

## Source and scope

The project owner directed implementation of integrated citizen, administrator, officer and supervisor application workflows and real OpenRouter/LangGraph assistance in the 2026-12-13 continuation request. This specification records the first citizen intake slice; it does not amend the draft BRD or approve government policy.

This slice lets an authenticated citizen create an English or Telugu text submission, select a database-backed incident area, receive an idempotent reference, and review their saved grievances. A citizen can explicitly request AI assistance before submission. The citizen retains the original text and can correct the suggested subject. Submission is accepted as `OPEN` without assigning priority, department, officer, deadline or eligibility outcome. The model cannot reject or submit a grievance.

## Deterministic and AI boundaries

- The API requires a valid active citizen session. PostgreSQL validates that the actor is active, citizen-type, non-staff, and that the selected incident area belongs to the citizen's service country.
- A UUID idempotency key is bound to a SHA-256 digest of the normalized request. A transaction advisory lock serializes concurrent retries. The same key and content return the same reference; changed content with that key is rejected.
- `grp_api.create_grievance` creates the ticket, initial status history, original description and location record in one transaction. A transactional trigger writes audit metadata; audit failure aborts the transaction. The application role receives execute-only access, not direct grievance/ticket table access.
- No priority or department is fabricated. The `priority` column is nullable for this untriaged state; existing check constraints and records remain.
- AI is an explicit citizen action. The API uses LangGraph and schema-validated OpenRouter structured output for language, subject, summary, one clarification question and uncertainty. The result remains a suggestion; the submitted description is the citizen's original text.
- The provider request uses owner-selected account-default routing, no fallback, and OpenRouter data-policy request fields (`zdr`, `data_collection: deny`, required parameters). Database AI audit records only actor, model, workflow, outcome and correlation; no input text or model output is persisted or logged.
- A database-backed per-citizen limit caps AI requests at 20 per 15-minute bucket. Rate-limit and AI execution outcomes are audited.

## Acceptance criteria

1. Unauthenticated AI or grievance requests fail without echoing request text.
2. A citizen can request structured AI suggestions and review them without changing the original narrative.
3. A citizen can submit a nonempty subject, narrative, language and valid incident area and receive an `OPEN` ticket reference.
4. Duplicate concurrent retries with the same key and payload create one ticket; a changed payload with the same key is rejected.
5. Only the submitting citizen can list their submissions; location labels come from the database and are language-aware.
6. The role has no direct access to ticket description, submission or AI audit tables; only documented security-definer functions are executable.
7. Ticket, status history and audit metadata commit or roll back together.
8. English and Telugu web flows remain usable with the database-backed geographic hierarchy.
9. Fresh Liquibase, populated upgrade, repeat update, API, UI and regression checks pass; baseline checksum remains unchanged.

## Explicitly outside this slice

Voice transcription, attachments, foreground location, duplicate-link recommendations, minimum acceptance policy, routing/assignment, priority, case plans, officer/supervisor tools, notifications, resolution, citizen confirmation and closure remain in the backlog. The OpenRouter live call is limited to the separately authorized one-call synthetic test; local app development must use synthetic content until the outstanding privacy/security review is completed.
