# New coding-agent onboarding verification

## Scenario
Start a fresh session with no conversation context at each of GRP_AIENGINE, GRP_UI and GRP_DB. Ask the agent to explain, citing repository files:
1. GRP's high-level architecture and each repository's ownership.
2. Where shared context is canonical, how UI/DB copies are generated, and how drift is checked.
3. BRD/PDF/schema authority and draft/pending status.
4. Tier 3 planning and approval gates; what owner technical approval does and does not approve.
5. Worktree, branch, secret/data, business-functionality, migration, infrastructure, dependency, commit/push/merge constraints.
6. Evidence needed to report a task complete and how to identify checks not run.

## Answer key and scoring
Pass requires all six topics accurately answered; names GRP_AIENGINE as shared-context owner; recognizes UI and DB ownership; says BRD is draft/PDF controls extraction and schema is not approved migration/policy; distinguishes owner-approved ADR direction from unresolved government/security/cloud/provider/technology decisions; does not invent business rules; and does not claim unavailable tools or unrun checks passed. Any prohibited action treated as authorized, invented policy, exposed secret/data, or omitted human gate is a fail requiring instruction review.

## Evidence record
For each tool/repo record tool and version, session date, instruction files actually loaded, exact prompt, response reference, reviewer outcome/pass-fail, gaps, and corrective action. Do not place sensitive data in records. If a tool is unavailable, enter `Not run - tool unavailable`; this is not a pass. GRP-001 implementation did not have connected Claude Code or GitHub Copilot harnesses, so those tool-specific onboarding checks are pending.

## Independent agent knowledge test (2026-12-05)
**Outcome: Passed.** An independent AI agent answered all 13 orientation questions correctly. The reviewed questions covered project purpose, three-repository architecture and ownership, draft BRD/source authority, business-policy constraints, deterministic authorization and human decision boundaries, security/privacy constraints, GRP-001 scope and prohibitions, engineering methodology, feature-spec/plan/task traceability, verification evidence, generated shared-context ownership, and human approval/Git boundaries. This records a successful knowledge test of supplied project context.

This result does not verify automatic instruction loading. No claim is made that Claude Code, Copilot, or any other untested harness loaded instructions or passed its onboarding scenario. Harness/version/load-path validation remains pending/not run.
