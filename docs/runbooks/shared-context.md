# Shared context synchronization

Run from the multi-repository workspace root with Python 3:

- Generate/update mirrors: `python GRP_AIENGINE/scripts/sync_context.py`
- Read-only check: `python GRP_AIENGINE/scripts/sync_context.py --check`
- Documentation verification, including shared-context check: `python GRP_AIENGINE/scripts/verify_docs.py`

The sync script has an explicit source allowlist. The authoritative context identity is SHA-256 over the ordered allowlist entries, each containing a normalized-content SHA-256 and byte count. Git revision and working-tree state are provenance only; changes to HEAD alone do not create drift. Provenance records the source revision when Git is available and names canonical paths with uncommitted changes. A clean commit identifies the committed canonical snapshot; an uncommitted state identifies the revision as its base and the changed canonical paths, while the content digest identifies the actual snapshot.

Canonical inputs are UTF-8 text. Before hashing or copying, CRLF and lone CR line endings normalize to LF, so Git checkout settings and Windows/Linux checkout line endings produce the same context identity. Mirrors are written with LF. Manifest serialization is stable sorted JSON with no timestamps. The manifest is excluded from its own content digest; `integrity_sha256` separately hashes the manifest fields while omitting itself. Check mode validates that integrity and the canonical content identity without comparing provenance to current HEAD.

Before writing, the tool validates the canonical allowlist and both destination repositories. Existing symlinks, Windows reparse points/junctions, path escapes, and unexpected files under `docs/shared` cause a nonzero error. It preserves unexpected files. Generated files use securely created unique temporary files followed by atomic per-file replacement. The tool does not provide a transaction across files or repositories and does not claim concurrent-writer protection. Check mode does not mutate files.

Exit codes: sync 0 success; 2 missing canonical source or target repository; 3 check-mode missing mirror/content drift; 4 unexpected files; 5 unsafe symlink/reparse/path; 6 other I/O failure. The verifier returns 0 for success and 1 for any failed documentation check.

The scripts do not stage/commit/push and do not access production or secrets. They require sibling directories named GRP_AIENGINE, GRP_UI and GRP_DB; `--workspace` may point to a temporary fixture root for failure-mode verification.
