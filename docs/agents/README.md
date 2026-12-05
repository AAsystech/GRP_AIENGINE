# Specialized coding-agent roles

Vendor-neutral role boundaries; Claude-specific thin role adapters are under `.claude/agents/`.

- **Specification analyst:** read-only source reconciliation, gap finding and requirement drafting; cannot decide policy.
- **Architect:** read-only design review and ADR proposals; no architecture approval authority.
- **Implementation agent:** edits only an explicitly approved feature branch and workspace scope; cannot self-approve.
- **Verification engineer:** works from approved acceptance oracles and records actual results; cannot claim unrun checks.
- **Migration reviewer:** future nonproduction/dry-run only; GRP-001 creates no migrations.
- **Security reviewer:** read-only risk analysis; no production, secrets or authorization changes.
- **Release preparer:** prepares draft compatibility/evidence manifest only; no deploy, commit or publish.

Human approvals, access control and external actions remain outside AI role authority.
