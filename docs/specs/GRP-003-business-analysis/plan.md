# GRP-003 execution plan

## Execution sequence

1. Verify clean `main`, expected `origin/main` foundation commit, remotes, canonical files and repository instructions across AIENGINE/UI/DB.
2. Create `feature/GRP-003-business-analysis` from verified local `main` in all three repositories.
3. Update the canonical decision register and make only the authorized current-status/instruction corrections. Preserve BRD, schema snapshot, checksums and GRP-001 historical evidence.
4. Build the 20-item development backlog from existing FR/BO/BR/BQR/UC/UAT inventories; preserve source priorities, explicit deferrals, source identifiers and candidate/not-run UAT status.
5. Write the GRP-003 spec, plan, tasks and verification record.
6. Run the existing GRP_AIENGINE verification suite and documentation checks, synchronize the allowlisted shared context, then run sync check mode.
7. Verify all 25 allowlisted canonical files against both mirrors; inspect diffs, untracked deliverables, changed-file scope and working-tree/branch state for all repositories.

## Repository responsibilities

- **GRP_AIENGINE:** canonical business decisions, architecture/context, requirements/backlog, feature documents, script execution and synchronization source.
- **GRP_UI:** update only generated shared-context mirrors and narrowly necessary local instruction wording about completed GRP-001/authorized feature scope.
- **GRP_DB:** update only generated shared-context mirrors and narrowly necessary local database snapshot/ownership and feature-scope status text.

## Dependencies and sequencing

All three clean `main` branches and canonical source files are prerequisites. Decision-register edits precede backlog generation; source inventory and decision status feed the backlog. The canonical changes precede sync; sync precedes check mode and mirror comparison. DEV-01 is the next proposed application task, requiring separate human approval. Within the later product roadmap, prompt registration follows minimum acceptance and must not wait unnecessarily for routing or planning. Cross-cutting controls develop alongside their feature consumers.

## Verification approach

Use only the existing checks requested by the owner: standard-library unittest discovery, `sync_context.py`, its `--check` mode, `verify_docs.py`, and `git diff --check` / `git status --short` in each repository. Independently parse CSV and assert exact 208 unique FR coverage, all 25 D and UAT IDs, valid source references, valid DEV dependencies, preserved source priorities and candidate/not-run UAT states. Inspect new untracked files separately. Do not alter tests or verification scripts. Record actual commands and exit codes in `verification.md`.

## Risks and limitations

- Owner directions are PoC scope and not formal government policy; avoid policy overstatement.
- Actual PostgreSQL compatibility, deployed migration history and hierarchy/reference data are unverified; do not connect or execute database artifacts.
- Provider choices, detailed privacy/retention, acceptance thresholds and external-system integration remain pending/deferred.
- UAT entries are candidates only and must not be described as executed.
- The BRD remains draft; original Must priorities and wording must remain intact.
- AC-12 remains pending until human acceptance.
