# Engineering conventions

- UTF-8 text; Markdown headings in logical order; stable IDs for requirements, tasks, ADRs and evidence.
- Requirements quote or faithfully summarize their source and identify source section/ID and status (draft, proposed, approved, pending).
- Keep one canonical copy of shared engineering instructions in GRP_AIENGINE. UI/DB shared files are generated and carry source revision/content digests.
- Specifications use `docs/specs/GRP-NNN-name/{spec,plan,tasks}.md`; include numbered requirements, acceptance, scope, dependencies, risks and evidence.
- Each task states requirement refs, dependencies, expected artifacts, objective verification, status and completion evidence.
- Never describe a command as passed unless it was run; record exact command, exit code and unrun checks.
- Do not put credentials, tokens, real citizen data or production connection details in docs, fixtures, examples or logs.
- Keep platform-specific tool adapters thin and aligned with that tool's actual loading rules; do not assume instructions enforce permissions.
- Human owner/reviewer identities must come from the project owner; keep `.example` placeholders otherwise.
