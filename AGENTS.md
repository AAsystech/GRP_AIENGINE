# FixZup — GRP_AIENGINE Engineering Instructions

## 1. Purpose

GRP_AIENGINE is the backend and AI orchestration engine for FixZup.

This file is the single authoritative source of engineering instructions for coding agents working in this repository.

Coding agents are responsible for understanding, implementing, testing and verifying authorized development work. Humans retain ownership of business requirements, architectural decisions, security policies, publication of changes and deployment.

## 2. Repository boundaries

FixZup consists of three independent repositories:

- `GRP_AIENGINE`: Backend, APIs, authentication, authorization, business services and runtime AI agents.
- `GRP_DB`: Database schema, migrations, seed data and database lifecycle.
- `GRP_UI`: Web and mobile applications, user experience and design.

Each repository owns its documentation and implementation.

Read sibling repositories when cross-repository context is required. Do not modify another repository unless the human explicitly includes it in the authorized scope.

Do not create additional repositories, duplicate shared documentation or introduce context synchronization mechanisms.

## 3. Project context

Consult the relevant authoritative documents before implementing changes:

| Document | Purpose |
|---|---|
| `README.md` | Repository overview and quick start |
| `docs/REQUIREMENTS.md` | Business requirements and approved behavior |
| `docs/ARCHITECTURE.md` | Approved technical architecture |
| `docs/DECISIONS.md` | Architectural and business decision history |
| `docs/DEVELOPMENT.md` | Local development, commands and testing |
| `docs/BACKLOG.md` | Development status and pending work |

Read only the context relevant to the current task. Inspect the actual implementation before making assumptions.

Generated code graphs, historical documents and previous implementations may assist investigation but must not override approved requirements or decisions.

If authoritative documents conflict, identify the discrepancy and obtain human direction rather than silently choosing or inventing a requirement.

## 4. Engineering principles

- Prefer simple, maintainable and explicit implementations.
- Follow the approved architecture and existing repository conventions.
- Reuse existing functionality when appropriate.
- Avoid unnecessary abstractions, frameworks, dependencies and infrastructure.
- Do not create empty folders, placeholder modules or speculative functionality.
- Remove obsolete and duplicated implementations when their replacements are verified.
- Keep changes focused on the authorized task.
- Use meaningful names, typed contracts and clear module boundaries.
- Do not leave incomplete implementations disguised as working functionality.
- Keep generated files, temporary artifacts and development caches out of version control.

## 5. Implementation process

For every authorized task:

1. Understand the requested behavior and acceptance criteria.
2. Review relevant documentation, source code, contracts and tests.
3. Identify affected modules, dependencies and integration points.
4. Determine an implementation approach.
5. Implement the smallest complete solution.
6. Add or update relevant tests.
7. Execute applicable local verification.
8. Review the resulting changes.
9. Report completed work, verification results and remaining limitations.

For substantial changes, present the proposed approach before implementation.

Human approval is required for material changes to business behavior, architecture, security, database contracts or external integrations.

Routine implementation decisions within an approved scope do not require repeated human approval.

Do not automatically create specification, plan, task, verification or handoff documents for every development request.

## 6. Application and AI boundaries

Follow the application and agent architecture defined in `docs/ARCHITECTURE.md`.

Maintain separation between APIs, authentication, authorization, business services, database access, providers, storage and AI execution.

Runtime AI agents must remain independent within their defined responsibilities.

An agent may execute as a single node or an internal LangGraph subgraph according to its actual complexity.

Runtime prompts and skills belong to their respective agent directories and are separate from coding-agent instructions.

AI-generated outputs must be treated as untrusted until validated.

Authentication, authorization, eligibility checks, database integrity and protected business operations must be enforced deterministically by application code.

Do not allow models to execute unrestricted SQL, bypass authorization or independently approve protected business decisions.

Use native framework capabilities instead of introducing custom orchestration or persistence frameworks without approval.

## 7. Database and API integration

Treat the authorized GRP_DB schema and migrations as the database source of truth.

Do not create or modify database schemas from GRP_AIENGINE.

Use parameterized database operations, appropriate transactions and validated data contracts.

Preserve existing application and API compatibility unless a breaking change is explicitly approved.

Investigate integration failures at their actual source. Do not introduce permanent mocks, fallback data or fabricated responses to conceal failures.

## 8. Security and privacy

- Never expose, commit or log credentials, OTPs, session tokens or private user information.
- Keep secrets in approved environment configuration.
- Never hardcode credentials.
- Enforce authentication and authorization on protected backend operations.
- Validate untrusted requests, uploads, external responses and AI-generated outputs.
- Use synthetic data for routine development and automated testing.
- Do not transmit real citizen information to external providers without explicit privacy approval.
- Do not access production systems or use production credentials.
- Do not weaken security controls to make tests or integrations pass.
- Do not invent government policies, statutory requirements or official eligibility rules.
- Report discovered security vulnerabilities and unresolved risks.

## 9. Testing and verification

Implementation is not complete until applicable verification has been performed.

- Write meaningful tests for new and modified behavior.
- Include negative cases for authentication, authorization and validation.
- Run the retained automated unit suite with `uv run pytest -q`.
- The retained automated suite must not require a running or hosted database, live AI or OTP provider, or other external service. Replace database and provider interactions with mocks or appropriate test doubles.
- Unit test results do not verify application startup, persisted database behavior, live provider behavior or the complete citizen workflow. Report these as separate runtime, database integration or end-to-end verification concerns when they are in scope.
- When persistent behavior is in scope, unit tests alone do not verify database interactions; identify actual persistence verification as a separate requirement and report if it was not performed.
- Verify failure and recovery behavior where applicable.
- Do not delete, weaken or bypass valid tests to obtain passing results.
- Do not fabricate test results or claim unexecuted checks passed.

If verification cannot be completed, clearly identify the blocker and the affected functionality.

## 10. Documentation maintenance

Maintain one authoritative location for each engineering rule, business requirement and architectural decision.

Do not introduce competing instruction files or duplicate documentation.

Do not independently rewrite approved business requirements, architectural decisions or engineering policies.

Update factual documentation affected by implementation when authorized. Report required documentation corrections that are outside the approved scope.

Do not create historical documentation files solely to record routine implementation progress.

## 11. Git and operational boundaries

Coding agents may perform local Git operations required for authorized development work.

### Allowed operations

- Inspect Git status, diffs, branches, logs and repository history.
- Fetch changes from configured remotes.
- Create and switch local branches.
- Merge and rebase local branches.
- Resolve merge and rebase conflicts within the authorized scope.

### Restrictions

- Do not independently stage or commit implementation changes.
- Do not push changes or publish branches to remote repositories.
- Do not create or modify pull requests.
- Do not force push.
- Do not reset, stash, discard or overwrite existing human changes.
- Do not modify Git configuration, remotes, tags or repository protection rules.
- Do not rewrite published repository history.
- Do not deploy applications or provision hosted infrastructure.
- Do not perform unauthorized destructive database or filesystem operations.

Local staging, commits and history changes inherently required by an authorized merge or rebase are permitted solely to complete that integration. This exception does not authorize staging or independently committing implementation changes.

Inspect the working tree before creating, switching, merging or rebasing branches. Preserve existing human changes and stop if conflicts cannot be resolved safely within the authorized scope.

Publishing changes, pull request management, remote integration, release management and deployment remain exclusively human responsibilities.

After implementation and verification, leave the implementation changes unstaged and uncommitted in the working tree for human review.

## 12. Completion and handoff

Stop after completing the authorized implementation and applicable local verification.

Provide a concise final report containing:

- Implemented functionality.
- Important files and modules changed.
- Tests and verification performed.
- Actual verification results.
- Known limitations, blockers and unresolved risks.
- Any required human configuration or follow-up actions.

Leave all implementation changes in the working tree for human review.

Do not automatically begin another task, perform further branch integration, independently stage or commit implementation changes, push, publish, or deploy.
