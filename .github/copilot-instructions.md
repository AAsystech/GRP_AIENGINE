# GitHub Copilot repository instructions

Canonical shared engineering rules: root `AGENTS.md`. Copilot surfaces may load repository-wide instructions and agent instruction files differently; do not assume universal precedence or that links are automatically expanded. The mandatory constraints are repeated here so this adapter is independently useful:

- Read `AGENTS.md`, the approved spec/plan/tasks, and relevant `docs/` context before changes.
- Human approval controls intent, business policy, architecture, security decisions and proof. Never invent government rules or mark proposed BRD content as approved.
- Follow GRP_AIENGINE/UI/DB ownership boundaries; use only synthetic examples; do not access production or secrets.
- Tier 3 changes require approved spec and plan. Report actual verification and checks not run.
- Never edit generated `docs/shared/` mirrors directly.
- For GRP-001, do not implement app functionality, create migrations, install dependencies, create active CI/CD, provision infrastructure, or commit/push/merge.

For details and source provenance, read root `AGENTS.md`, `docs/architecture.md`, `docs/security.md`, `docs/engineering-playbook.md` and the relevant feature spec.
