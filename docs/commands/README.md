# Vendor-neutral AI command intents

Canonical workflow definitions are in `docs/engineering-playbook.md`; `.claude/commands/` contains Claude Code adapters. Add adapters for other tools only after confirming their supported invocation mechanism. Commands are workflow prompts, not access controls.

| Intent | Purpose | Approval/permission boundary |
|---|---|---|
| context | Load project instructions, requirements, ADRs and report scope | Read-only |
| specify | Draft numbered source-linked requirements and AC | Human approves intent |
| plan | Identify components, dependencies, risks and verification | Human approves Tier 2/3 design |
| test-first | Define tests/evals and expected oracle | Never change tests merely to pass |
| implement-task | Complete one approved task | Workspace only; no self-approval |
| verify | Run authorized checks and report exact evidence | No fabricated results |
| review | Review diff/security/policy risks | Review recommendation only |
| handoff | Record branch/task/files/checks/open risks | No external action |
| learn | Propose durable rule/test/ADR from recurring issue | Human reviews instruction change |
