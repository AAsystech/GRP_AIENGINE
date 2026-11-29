# Canonical shared context

GRP_AIENGINE owns common engineering instructions, requirements, glossary, architecture, security context, playbook and system ADRs. `scripts/sync_context.py` exports only its explicit allowlist to UI and DB. Edit canonical files here or in their owned canonical paths, then regenerate mirrors. Never edit generated UI/DB context directly. Manifest records Git revision when available and SHA-256 content digests for every allowlisted file, including uncommitted edits.
