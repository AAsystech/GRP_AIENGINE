# GRP-001: AI-First Repository Foundation

**Review:** Architecture review approved with corrections; this revision incorporates them.  
**Implementation status:** Foundation implemented; GRP-001 verification corrections completed locally on the approved feature branches; human acceptance and merge authorization pending.  
**Tier:** 3 — foundational engineering.  
**Canonical shared-context owner:** GRP_AIENGINE.  
**Scope:** Documentation, repository instructions, templates, repository hygiene, Python standard-library documentation sync/check scripts, and onboarding verification only.

## Source authority and reconciliation

Sources read: `GRP_foundation_review/ARCHITECTURE.md`, all starter files under `GRP_foundation_review/repositories/`, `_reference/GRP_BRD_readable.txt` (complete 1,751 decoded logical lines), and `_reference/schema.sql` (complete 1,360 decoded logical lines). The readable BRD says it was extracted from the original 47-page `GRP_BRD.pdf`; the PDF remains authoritative where the extraction or visual material differs. The BRD is v1.0, **Draft for business review**. Section 34 has eight stakeholder sign-offs pending; §31 shows 0 of 25 decisions reviewed. Do not represent draft requirements or illustrative policies as government-approved policy.

The BRD inventory is 16 business objectives (BO-01–16), 208 functional requirements (FR-001–208), 30 business rules (BR-001–030), 15 business quality requirements (BQR-01–15), 35 use cases (UC-01–35), 25 UAT scenarios (UAT-01–25), and 25 unresolved BA decisions (D-01–25). Its FR coverage is: identity (001–008), submission (009–018), screening/misuse (019–028), interpretation (029–038), registration (039–045), assignment (046–057), priority (058–062), case plans/tasks/follow-up (063–089), field/work orders (090–102), SLA (103–112), escalation (113–122), multi-department (123–132), resolution/closure/reopening (133–153), communications (154–161), intelligent assistance (162–171), analytics (172–185), business administration (186–197), security/access/audit (198–208). Preserve exact source identifiers and priority labels when building the requirements register; verify this grouping against the source during implementation.

BRD concepts for the canonical glossary include grievance, submission, accepted/registered grievance, unique reference/ticket, accountable owner, department, jurisdiction, lead/supporting department, priority, case plan/activity, field inspection, work order, SLA/resolution commitment, On Hold, escalation, resolution evidence, closure, reopening, sensitive grievance, internal/citizen-visible information, authorized reviewer, and human decision. Use the BRD's wording and distinguish a working glossary definition from approved policy. No definitions should imply unapproved SLA values, priority thresholds, eligibility, retention, authority or identity requirements.

The BRD's UAT-01–25 cover, in order: unverified submission; Telugu voice submission; incomplete grievance; obvious spam; unlawful-activity allegation; water routing; school infrastructure routing; medicine availability routing; all-three-department coordination; assignment notification; case plan; missing progress/reminder; approaching SLA; SLA breach; unauthorized expenditure; field inspection; premature closure; disputed resolution/reopening; out-of-jurisdiction access; leadership reporting; duplicate issue; unavailable officer; sensitive patient information; child safety; incorrect AI recommendation. Preserve expected outcomes from the BRD and label all proposed/unexecuted verification as not run.

All 25 unresolved decisions are: D-01 verification; D-02 languages; D-03 channels; D-04 assisted submission; D-05 eligibility; D-06 sensitive cases; D-07 duplicates; D-08 departmental hierarchy; D-09 officer responsibility; D-10 priority criteria; D-11 SLA targets; D-12 SLA calendar; D-13 plan approvals; D-14 reminders; D-15 escalation authority; D-16 cross-department ownership; D-17 work-order approvals; D-18 evidence; D-19 closure; D-20 reopening; D-21 officer availability; D-22 privacy/retention; D-23 reporting; D-24 PoC acceptance; D-25 existing grievance services. All remain pending.

Schema inspection: complete schema-only pg_dump, server 17.8 / pg_dump 18.3, defines schema `grp`, extensions `pg_trgm` and `pgcrypto`, 20 tables, 9 inline constraints and 52 separate `ALTER TABLE ADD CONSTRAINT` statements. These are distinct counts. Tables include AI requests/extractions, users and role/department mappings, departments, organizational units, categories, routing/escalation rules, tickets, assignments, attachments, comments, status history, field visits and work orders. It is an existing design artifact, not an approved migration or the business authority. It contains implementation-level choices and illustrative defaults (e.g. routing rule SLA default 48 hours, status/priority/channel enums, table-level deletion behavior); do not elevate these into requirements or policies. The schema must be separately reviewed for role/column naming consistency, ownership/grants, missing audit/workflow concepts, personal-data handling, extension availability, compatibility and migration strategy before use. Do not copy it into a repository as executable migration in GRP-001.

## Approved technical direction and remaining status

Project owner approved the overall technical and AI-first direction of ADR-001–ADR-012. Record this owner approval in each canonical ADR with date/evidence supplied by the project owner. Keep separate fields/status for technical validation, government business decisions, hosting/cloud selection, provider selection, security/privacy approvals and implementation readiness. They remain pending unless separately evidenced. The BRD's own business sign-offs remain pending.

## Requirements and planning-stage acceptance mapping

Planning-stage criteria are assessed against these three planning documents only; implementation criteria below are proposed for the later authorized foundation work. Each requirement maps to one or more criteria and a verification method. The implementation traceability CSV includes separate rows for all source IDs, UAT scenarios and all 14 engineering REQ IDs.

| Requirement | Planning acceptance criterion | Verification method |
|---|---|---|
| REQ-001-01 canonical AIENGINE ownership | AC-P01 names canonical owner and owned content | Inspect ownership/structure section |
| REQ-001-02 repo ownership boundaries | AC-P01 defines AIENGINE/UI/DB boundaries | Review proposed trees and owners |
| REQ-001-03 AGENTS and tool adapters | AC-P02 defines tool-specific loading and single source | Compare specified entry points to official tool mechanisms; harness check deferred |
| REQ-001-04 generated shared context | AC-P03 defines manifest, hashes, sync/check | Review deterministic sync design |
| REQ-001-05 BRD requirements/glossary | AC-P04 reconciles source inventory, terms, IDs and open decisions | Cross-check source IDs/counts against readable BRD; policy caveat check |
| REQ-001-06 ADR status | AC-P05 separates owner direction approval from pending decisions | Audit all 12 ADR status fields planned |
| REQ-001-07 architecture/security | AC-P06 identifies reviews and approvals still pending | Scan status language in plan |
| REQ-001-08 AI playbook/agents | AC-P07 includes workflow, role boundaries, DoR/DoD | Review playbook requirements |
| REQ-001-09 templates | AC-P08 enumerates required reusable templates | Compare structure inventory |
| REQ-001-10 gitignore | AC-P09 includes repo-specific ignore plan | Inspect per-repo task scope |
| REQ-001-11 cross-repo sync | AC-P03 and AC-P10 define canonical conflict resolution and release context | Review sync and ownership model |
| REQ-001-12 traceability/verification | AC-P04 and AC-P11 define testable verification and honest status reporting | Audit traceability/verification matrices |
| REQ-001-13 onboarding | AC-P12 defines onboarding guide and scenario | Review scenario and evidence expected |
| REQ-001-14 preservation/scope | AC-P13 states branch/history/remotes and prohibitions | Confirm approval gate and status checks |

### Planning-stage acceptance criteria (this revision)

- **AC-P01:** Ownership and target foundation files are specified for each repository; AIENGINE is the sole shared-context canonical owner.
- **AC-P02:** AGENTS.md is the canonical shared operational instruction source; CLAUDE.md uses Claude Code's supported import mechanism; Copilot's repository-wide `.github/copilot-instructions.md` and applicable agent instructions are designed for Copilot's loading behavior. No adapter assumes universal precedence. An onboarding scenario tests architecture, ownership, constraints, approval boundaries and prohibited operations. Actual harness validation remains pending.
- **AC-P03:** Python standard-library scripts `scripts/sync_context.py` and `scripts/verify_docs.py` are specified with deterministic generation, SHA-256 manifests, idempotency, missing-file/drift detection, non-mutating check mode and content digests. Revision metadata records applicable Git commit plus content digests so uncommitted canonical files are identifiable without relying solely on a commit SHA.
- **AC-P04:** The BRD source inventory, all identifier ranges/counts, key glossary coverage, UAT coverage and all 25 open decisions are reconciled; draft/policy caveats and schema's non-authoritative role are explicit.
- **AC-P05:** ADR-001–012 will record owner approval of overall direction, while government policy, hosting, security, privacy, provider selection and technology validation remain separately pending.
- **AC-P06:** Architecture/security plan distinguishes review required from completed approval.
- **AC-P07:** AI-first playbook requires explicit Definition of Ready and Definition of Done, tiered approval, human accountability, and documented commands/specialist roles.
- **AC-P08:** Spec, plan, tasks, ADR, policy decision, eval case and PR templates are specified.
- **AC-P09:** Customized .gitignore coverage is planned per repo without source masking.
- **AC-P10:** Cross-repo canonical/mirror update, verification, drift resolution and release compatibility process is specified.
- **AC-P11:** Every REQ maps to an AC and verification method; execution status is not misrepresented.
- **AC-P12:** Onboarding instructions and a test scenario with observable pass/fail evidence are specified.
- **AC-P13:** Feature branches are deferred until explicit implementation approval; preserve existing Git state, do not install dependencies, implement runtime/product features, provision, commit, push or merge.

### Proposed implementation-stage acceptance criteria

These are future criteria, not claims of completion.

- **AC-I01:** In each repository, create local branch `feature/GRP-001-repository-foundation` only after explicit human implementation approval; verify branch, base, status and unchanged remote/history before editing. No work on main.
- **AC-I02:** Materialize only approved documentation, templates, adapters, .gitignore files and two Python standard-library scripts; no runtime application, migration, dependency, active CI/CD or infrastructure artifacts.
- **AC-I03:** Reconcile requirements and glossary against the complete readable BRD and schema; retain original PDF authority, draft status and all unresolved decisions. Trace all 16 BO, 208 FR, 30 BR, 15 BQR, 35 UC, 25 UAT and 25 D identifiers into canonical source index and linked feature evidence.
- **AC-I04:** All 12 canonical ADRs record owner approval of technical direction and separately show pending government policies, hosting/cloud, security, privacy, provider and technology validation.
- **AC-I05:** Each repository's instructions load using its tool's documented mechanism and point to one source of truth. Run onboarding scenario in available tools; mark unavailable harnesses unvalidated.
- **AC-I06:** Sync script produces stable mirror bytes and SHA-256 manifest; repeated generation is idempotent; missing canonical files and drift fail; check mode changes no files; content digests identify uncommitted source changes and commit revision is recorded when available.
- **AC-I07:** `verify_docs.py` detects missing files, incorrect digests, broken expected links/placeholders and instruction/traceability omissions; returns meaningful nonzero status on failure without mutating files.
- **AC-I08:** Every implementation task has requirement refs, dependencies, artifacts, objective verification, status and completion evidence; unchecked until verified.
- **AC-I09:** Engineering playbook contains explicit DoR and DoD, onboarding scenario and human approval boundaries.
- **AC-I10:** Documentation verification outputs, repository states and limitations are recorded accurately; no commit/push/merge.

### Verification correction scope

This approved correction pass hardens malformed sync-manifest validation; closes structural traceability coverage for all 14 engineering requirements, 10 implementation acceptance criteria and 15 task definitions; checks referenced artifacts and mandatory documentation; and records original-source checksum status explicitly. Automated verification is structural evidence only and does not establish semantic business correctness. An independent agent knowledge test passed all 13 orientation questions; this is distinct from automatic instruction-loading validation, which remains pending for untested harnesses.

## Out of scope

FastAPI, LangGraph, Expo, database migrations or schema changes, active CI/CD, infrastructure, runtime prompts/evals, dependencies, business behavior, business policy approval, cloud/provider procurement, and commit/push/merge.
