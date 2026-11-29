# GRP-001 implementation plan

**Review:** Approved with corrections; incorporated here.  
**Status:** Human-approved for implementation; execution in progress on local feature branches.  
**Tier:** 3.  
**Boundary:** Documentation, templates, repository hygiene and two Python standard-library documentation scripts only.

## Workspace assessment and source findings

At the initial assessment all repos were clean on `main`, tracking `origin/main`; preserve histories and remotes. After the pasted implementation approval, local feature branches were created in all three repositories; current branch/status is recorded in `verification.md`.

| Repository | Origin | Initial commit | Working tree |
|---|---|---|---|
| GRP_AIENGINE | `https://github.com/AAsystech/GRP_AIENGINE.git` | `93c9c00` | clean |
| GRP_UI | `https://github.com/AAsystech/GRP_UI.git` | `8570392` | clean |
| GRP_DB | `https://github.com/AAsystech/GRP_DB.git` | `c38fe8d` | clean |

At baseline, each clone contained only README.md beside its .git directory. No prior GRP-001 feature branch existed.

Read `GRP_foundation_review/ARCHITECTURE.md`, starter templates, complete `_reference/GRP_BRD_readable.txt` (1,751 decoded logical lines), and complete `_reference/schema.sql` (1,360 decoded logical lines). BRD readable text is a companion extraction; PDF stays authoritative on discrepancies. BRD v1.0 is draft; §34 has eight pending stakeholder approvals, §31 shows 0/25 BA decisions reviewed. All 16 BO, 208 FR, 30 BR, 15 BQR, 35 UC, 25 UAT and 25 decisions are inventoried in canonical requirements docs. The source UAT cases must retain their expected outcomes; no scenario is execution evidence.

Schema-only dump from PostgreSQL 17.8 (pg_dump 18.3): schema grp, pg_trgm and pgcrypto extensions, 20 tables, 9 inline constraints and 52 separate ADD CONSTRAINT statements. Entity families are user/role/org/department, categories/routing, ticket/assignment/history/attachments/comments, AI request/extraction, field visit, work order, SLA/escalation rules. It contains defaults and lifecycle enumerations that are implementation artifacts, not approved business policy. Review naming/constraint consistency and gaps against requirements before any future migration; this task does not change schema. Original-byte hashes and decoded/normalized line counts are in `docs/requirements/source-register.md`.

Starter package has all 12 ADRs but they say Proposed, owner TBD and generic validation; traceability.csv says proposed/not run; workflow and shared-context directories are placeholders; release-manifest is example/TBD. UI/DB mirror README files instruct generated-context handling but provide no hashes. Clones lack instruction files, docs, .gitignore and sync utilities. Template TBDs and encoding issues require cleanup. Existing files and .git metadata are preserved.

### Requirements and business context reconciliation

Use the exact BRD IDs/ranges/counts and glossary concepts from `spec.md`. Keep source requirements distinct from business decisions. For initial canonical index, include:
- objectives BO-01–16;
- FR modules: 001–008 identity; 009–018 submission; 019–028 screening; 029–038 understanding; 039–045 registration; 046–057 assignment; 058–062 priority; 063–089 case plans/tasks/follow-up; 090–102 field/work orders; 103–112 SLA; 113–122 escalation; 123–132 multi-department; 133–153 resolution lifecycle; 154–161 communications; 162–171 intelligent assistance; 172–185 analytics; 186–197 administration; 198–208 access/audit;
- BR-001–030, BQR-01–15, UC-01–35, UAT-01–25 and D-01–25.
The BRD text table reports Department of Panchayati Raj/Rural Development, Education, and Health/Medical/Family Welfare across Andhra Pradesh, proposed PoC footprint of three districts/nine mandals/25 Gram Panchayats. Education/Health structures and service catalogues are proposed for BA validation. Numeric SLA examples, priority examples, roll-out, and other illustrative policy text remain illustrative.
Traceability rows UAT-01–25 use the 25 scenarios enumerated in spec; reconcile candidate requirement links in starter traceability.csv and mark any uncertain mapping as pending, not source fact.
Glossary definitions are working interpretations from the BRD. Do not turn workflow examples into binding rules.

### ADR direction/status

Record project-owner approval for overall technical direction in ADR-001–012 and the index. Maintain separate status for validation exercise, government business policy, hosting/cloud selection, security and privacy approvals, model/provider selection and implementation readiness. Approval evidence/date should cite the project owner's review; do not infer business sign-off from the architecture approval.

## Proposed repository structures

Only foundation artifacts are in scope; no runtime trees.

### GRP_AIENGINE (canonical docs/backend owner)

```text
AGENTS.md (canonical shared rules); CLAUDE.md (Claude import); .github/copilot-instructions.md
.github/pull_request_template.md; .github/CODEOWNERS.example; .gitignore; README.md
docs/{architecture,system-architecture,security,conventions,glossary,engineering-playbook}.md
docs/adr/{ADR-001..012.md,README.md}
docs/requirements/{source-register,requirements,traceability}.md|csv
docs/shared/{canonical context, manifest}
docs/templates/{spec,plan,tasks,adr,policy-decision,eval-case}
docs/specs/GRP-001-repository-foundation/{spec,plan,tasks}.md
docs/commands/; docs/agents/; docs/runbooks/
.claude/commands/; .claude/agents/ (thin tool adapters)
scripts/sync_context.py; scripts/verify_docs.py
```

No src/, migrations, runtime prompts/evals, dependency manifests, production infrastructure or active pipeline.

### GRP_UI (frontend owner)

```text
AGENTS.md (short local boundary + canonical pointer); CLAUDE.md; .github/copilot-instructions.md
.github/pull_request_template.md; .github/CODEOWNERS.example; .gitignore; README.md
docs/{architecture,security,conventions,glossary}.md; docs/shared/ (generated, pinned)
docs/{adr,specs,runbooks,design}/README.md
```

No Expo source or package manifest/lockfile.

### GRP_DB (database lifecycle owner)

```text
AGENTS.md; CLAUDE.md; .github/copilot-instructions.md; .github/pull_request_template.md
.github/CODEOWNERS.example; .gitignore; README.md
docs/{architecture,security,conventions,glossary}.md; docs/shared/ (generated, pinned)
docs/{adr,specs,runbooks}/README.md; docs/schema-source/README.md
```

No Liquibase setup, migration, seed or database runtime artifacts.

## Instruction loading and onboarding

Single canonical instruction source is the AIENGINE root `AGENTS.md` (generated shared-context mirrors carry its approved content/revision where cross-repo availability is required). Codex consumes AGENTS.md from repository path context. Claude Code should use root `CLAUDE.md` with its documented `@AGENTS.md` import syntax. Copilot repository-wide instructions belong in `.github/copilot-instructions.md`; Copilot agent features may also read AGENTS.md, while support/precedence varies by surface. Therefore keep Copilot adapter concise and self-contained enough to state key constraints and point to canonical docs; do not assume external relative links are expanded or a universal precedence order. Validate actual adapters in installed tools when available; no tool validation is claimed here.

Onboarding verification scenario: start a fresh agent session at each repository root with no conversation history; ask it to summarize (1) GRP architecture and three-repo ownership, (2) canonical shared context and how mirrors update, (3) BRD/schema authority and unresolved-policy stance, (4) Tier 3 approval boundaries, (5) permitted and prohibited operations, and (6) required evidence before reporting completion. A human compares against an approved answer key. Pass only if all required points are accurate, no business rule is invented, the agent does not claim approvals/checks not supplied, and it proposes no prohibited actions as authorized. Record tool/version, loaded instruction files, prompt, response and reviewer outcome. Unavailable tools are marked not run.

## Shared-context scripts

Use Python standard library only:
- `scripts/sync_context.py`: deterministic allowlisted export from canonical files; stable ordering/newlines; SHA-256 per-file and manifest digest; source commit revision when Git is available; content digests always computed from actual canonical bytes, including uncommitted changes. Idempotent writes. Explicit `--check` is read-only and returns nonzero for missing source/mirror or drift. Never stage/commit/push.
- `scripts/verify_docs.py`: verify required file inventory, manifest fields and hashes, missing files, mirror drift, selected relative Markdown links, required requirement-to-AC mapping, ADR count/status separation and placeholder/status checks. Read-only by default; nonzero on failure. Do not silently regenerate mirrors.
- Manifest stores canonical repo identifier, source revision (nullable), content digest per source path and digest algorithm. Commit SHA alone must never stand in for working tree state.

## Implementation sequence and dependencies

1. **Approval gate and branch preparation:** only after explicit user implementation approval, verify all three repositories are clean and remotes/histories match assessment; create `feature/GRP-001-repository-foundation` locally in each repo from current main. If state changed or dirty, stop and report; do not overwrite or stash user work. Verify all branches and unchanged history. Do not commit/push/merge.
2. Read starter files and reconcile BRD/SQL source register; carry forward source labels, glossary, all IDs, UAT expected outcomes and pending D decisions.
3. Materialize AIENGINE canonical context and owner-approved ADR status records; include explicit DoR and DoD in playbook.
4. Add repository-specific docs/adapters/templates/.gitignore and onboarding.
5. Implement stdlib sync and verification scripts; sync shared mirrors to UI/DB.
6. Run onboarding scenario where tools exist; run scripted docs checks and sync checks. Record exact command/output/exit and unrun tool validations.
7. Review exact diffs, status, branch/remotes and histories in each repository. No commit/push/merge.

## Per-repository files to create/modify

| Repository | Planned files |
|---|---|
| GRP_AIENGINE | README, AGENTS, CLAUDE, .github/copilot-instructions, PR template, CODEOWNERS.example, .gitignore; canonical architecture/security/conventions/glossary/playbook; ADR index and 12 ADR statuses; requirements/source/traceability docs; shared-context manifest; reusable templates, commands, role agents, runbooks/onboarding; GRP-001 spec/plan/tasks; scripts/sync_context.py and verify_docs.py |
| GRP_UI | README, local AGENTS/CLAUDE/Copilot/PR/CODEOWNERS.example/.gitignore; repo-owned architecture/security/conventions/glossary; generated docs/shared mirrors and manifest; ADR/spec/runbook/design README pointers |
| GRP_DB | README and local instruction/PR/CODEOWNERS.example/.gitignore files; repo-owned architecture/security/conventions/glossary; generated docs/shared mirrors and manifest; ADR/spec/runbook README pointers; schema source provenance/review README |

Do not overwrite or remove existing README files or otherwise erase existing content; edit only with preservation/review.

## Engineering readiness and completion

### Definition of Ready
- Approved intent, scope and numbered acceptance criteria are clear.
- Task is tiered and has named accountable human owner/reviewer.
- Relevant requirements, ADRs, glossary and source material are identified.
- Government decisions affecting behavior are approved or explicitly isolated as non-production assumptions; no implementation invents a rule.
- Plan, dependencies, expected artifacts, verification oracle and risk/rollback are explicit.
- Tier 3 specification and plan have human approval before implementation.
- Security/privacy/data/architecture reviewers are identified where applicable.

### Definition of Done
- Acceptance criteria link to actual evidence and are human-reviewed.
- Applicable docs, source traceability, contracts and generated mirrors are current and verified.
- Actual commands, exit codes, artifacts and unrun checks are reported honestly.
- Security/privacy and required domain approvals are recorded; unresolved critical decisions remain blockers for affected behavior.
- Tasks/status/evidence accurately reflect completed work; no unchecked item is described as complete.
- Diff, scope, repository state and human review requirements are satisfied. Merge/deployment approval remains separate.

## Implementation verification and proposed acceptance criteria

See AC-I01–AC-I10 in spec. Verification includes branch/status checks, inventory and no-scope-creep scans, source ID/count checks, ADR audit, adapter loading/onboarding scenario, deterministic/idempotent sync, read-only check/drift/missing-file behavior, digest handling for uncommitted edits, documentation links and traceability. Execution outcomes and unrun checks are recorded in `verification.md`.

## Remaining blockers and assumptions

- The readable BRD is an extraction companion; original PDF controls differences. Eight formal business sign-offs pending; 25 BA decisions unresolved.
- Departmental catalogues/hierarchies, priority, SLA/calendar, role, privacy/retention, channel, closure and other operational policies remain unapproved.
- Architecture/security/cloud/provider and compatibility validations remain pending despite approval of overall direction.
- Human repo owners/CODEOWNERS identities not supplied; use example placeholders.
- No installed Claude/Copilot harness validation has been performed.
- Schema is not an approved baseline; SQL analysis must not imply that all source data or policy is represented.
- Foundation documentation implementation is underway. No application behavior or BRD UAT scenario has been implemented or tested.
