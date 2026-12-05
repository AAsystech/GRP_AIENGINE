# GRP AI-first engineering playbook

## Operating principle
AI agents draft and implement approved work; humans own intent, business rules, architecture, review, approval and evidence. Tool instructions are context, not permission enforcement. Humans review generated code and tests independently.

## Lifecycle
Context → specify → plan → verification criteria/evals first → implement small slices → verify → human review → authorized commit/PR → learn. Preserve one canonical feature spec and trace evidence through all affected repos. Do not weaken checks to make work appear complete.

## Risk tiers
- **Tier 1:** small, low-risk change; issue and acceptance bullets, targeted checks, one human review.
- **Tier 2:** standard feature; spec/plan/tasks for substantial changes, feature-owner approval, relevant test/regression and review.
- **Tier 3:** auth/data/prompt/model/graph/API/DB/major architecture or foundational work; approved spec/plan before implementation; threat/impact review; domain/architecture/security/DB approval as relevant; applicable verification, adversarial evaluation, compatibility/migration/staging/UAT and rollback evidence before production authorization.

## Definition of Ready
- Approved intent, scope and numbered acceptance criteria are clear.
- Risk tier and accountable human reviewer are known.
- Relevant source requirements, ADRs, glossary and dependencies are identified.
- Decisions affecting behavior are approved or clearly isolated as non-production assumptions; no policy is invented.
- Plan defines artifacts, verification oracle, risks and rollback/impact.
- Tier 3 spec and plan have explicit human approval; relevant security/privacy/domain reviewers are identified.

## Definition of Done
- Every acceptance criterion links to actual evidence reviewed by a human.
- Applicable documentation, traceability, contracts and generated context are current and verified.
- Actual commands, exit codes, artifacts and checks not run are reported honestly.
- Required domain/security/privacy approvals are recorded; unresolved decisions block affected behavior.
- Task status and completion evidence match what was actually done.
- Diff and repository state meet scope; commit, merge, deployment and production approvals remain separate gates.

## AI roles and reusable workflows
Vendor-neutral workflow roles: specification analyst (read-only); architect (read-only); implementation agent (approved workspace only); verification engineer (defines and runs authorized checks); migration reviewer (dry-run/nonproduction only); security reviewer (read-only); release preparer (manifest draft only). No AI role approves its own work, policy, deployment, destructive operation or access grant.

Reusable command intents: `/context`, `/specify`, `/plan`, `/test-first`, `/implement-task`, `/verify`, `/review`, `/handoff`, `/learn`. Tool-specific command files are adapters; this playbook is the vendor-neutral behavior source. Runtime AI workflows for GRP product are separate from coding-agent roles.

## Context and handoff
Start from AGENTS.md, README, architecture, security, conventions, glossary, relevant ADRs, approved spec/plan/tasks and pinned shared context. Record branch, spec/task IDs, changed files, commands and exit codes, evidence, open questions and remaining risks at handoff. Repeated corrections become canonical docs, checks or ADRs after human review.

## Approval boundary
AI may draft recommendations and propose changes. Authorized humans make government decisions, approve significant design, handle sensitive cases, authorize spending, approve security/cloud/provider choices and accept evidence. No production access/deployment or secret handling by agents. A passing check is evidence for its scope, not general authorization.
