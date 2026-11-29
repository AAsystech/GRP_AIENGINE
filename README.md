# GRP_AIENGINE
AI-enabled Government Resource Planning backend, business services, LangGraph agents, APIs and orchestration.

## Repository foundation
GRP_AIENGINE is the canonical owner of shared GRP architecture, business requirements, glossary, ADRs, engineering instructions and shared context. The approved technical direction does not mean technology validation or government/security/cloud approvals are complete. The BRD is draft and the original PDF is authoritative. Read `AGENTS.md`, `docs/architecture.md`, `docs/security.md`, `docs/requirements/`, `docs/engineering-playbook.md`, and relevant ADRs before work.

Current contents establish documentation and engineering workflow only. Backend/runtime dependencies and application code have not been initialized. For the three-repository overview, source status and onboarding scenario see `docs/runbooks/onboarding.md`. From the workspace root, synchronize generated UI/DB context with `python GRP_AIENGINE/scripts/sync_context.py`; verify without mutation using `python GRP_AIENGINE/scripts/sync_context.py --check` and `python GRP_AIENGINE/scripts/verify_docs.py`. These scripts use only the Python standard library.
