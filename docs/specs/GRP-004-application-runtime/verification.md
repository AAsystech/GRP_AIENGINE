# GRP-004 / DEV-01 - Verification

Implementation status: Project owner accepted GRP-004 / DEV-01 following successful final GitHub technical review. AC-18 is accepted; AC-13 device execution is deferred and accepted as non-blocking.

| Criterion | Status | Evidence / limitation |
|---|---|---|
| AC-01 Python runtime | Pass | Python 3.12.14 pinned in `.python-version`; uv.lock frozen install succeeded; FastAPI starts. |
| AC-02 Backend API | Pass | Readiness checks the minimum ticket-column read contract and expected Liquibase changeset history via a SECURITY DEFINER status function. `/health/live` remains independent; runtime/demo routes are registered only in development. |
| AC-03 PostgreSQL runtime | Pass | Local PostgreSQL 17.6 Alpine; pg_trgm and pgcrypto verified. Bound to localhost at `127.0.0.1:55435` because 5433 was occupied. |
| AC-04 Baseline preservation | Pass | `baseline/schema.sql` is byte-for-byte source, SHA-256 `163ada722f51b7810469dfd91e1e66830bce6279b98e6c3dce12d4c0aca4df98`; local schema inventory: 22 tables, 3 views, 66 constraints, 12 explicit indexes. Provider/session-only transformations documented. |
| AC-05 Database integration | Pass | Two database-backed integration tests against the disposable local PostgreSQL instance cover 22 tables, 3 views, 66 constraints, 12 explicit indexes, 18 sequences, extensions, Liquibase history, app-column reads, protected-table denial, schema-write denial, parameterized reads, and transaction behavior. |
| AC-06 Liquibase | Pass | Fresh transactional update, validate, SQL preview, repeat update, structural baseline adoption, same-count schema rejection, injected mid-baseline rollback, isolated rollback probe, and incompatible-schema rejection succeeded. Adoption compares columns/types/nullability/defaults/identity, constraints, indexes, sequences and ownership, views, and extensions before a one-changeset baseline-only `changelogSync`; the subsequent update runs later changesets normally. |
| AC-07 LangGraph | Pass | Compiled StateGraph with typed state, explicit transitions, deterministic mock provider, and structured validation. |
| AC-08 Workflow validation | Pass | English and Telugu workflow transport, invalid inputs, and malformed mock output handled by backend tests. No language quality is claimed. |
| AC-09 Frontend runtime | Pass | Expo SDK 58.1.1, Expo Router, React Native/Web, strict TypeScript 6.0.3; compatibility check, typecheck, web export and Android bundle export succeeded. Runtime status shows loading/ready/unavailable and polls every five seconds. |
| AC-10 Contract integration | Pass | Canonical OpenAPI generated from FastAPI; `swagger-typescript-api` 13.15.0 generates the UI types from that artifact. |
| AC-11 End-to-end integration | Pass | Playwright against Expo, FastAPI/LangGraph and PostgreSQL: 4 passed, including runtime-status polling after backend loss. |
| AC-12 Failure handling | Pass | Remote URLs, all URL query/fragment overrides, and target-affecting PostgreSQL environment settings are rejected before engine/connection creation; URL-encoded credentials remain supported. Database readiness outage, incomplete migration history, malformed provider responses, and UI unavailable-state refresh are covered. |
| AC-13 Mobile compatibility | Deferred (accepted) | Android JS bundle export succeeded. Android device execution was not run and is accepted by the project owner as a deferred, non-blocking validation activity. |
| AC-14 Reproducibility | Pass | Python/Node runtime pins, uv/npm lockfiles; startup reused owned processes, verified live API/frontend probes, aborted before launching services on a simulated migration exit failure, rejected an occupied API port, honored API/web overrides 8010/8083, and shutdown stopped only those test-owned processes while retaining PostgreSQL and existing default services. Credentials are URL-encoded in generated test URLs. |
| AC-15 Repository boundaries | Pass | DB schema/migrations in GRP_DB; API/runtime/OpenAPI in GRP_AIENGINE; UI in GRP_UI. |
| AC-16 Development safety | Pass | Synthetic-only localhost resources. No Neon/production access, external AI, cloud provisioning, or committed secrets. No commit, push, PR or merge. |
| AC-17 Existing verification | Pass | Final integrated run: 35 backend/API tests, 7 DB test methods (including 2 live local PostgreSQL tests), TypeScript, and 4 Playwright tests passed. Baseline derivation and Liquibase fail-fast regressions passed; `verify_docs.py`, shared-context sync `--check`, and all three `git diff --check` runs are recorded below. |
| AC-18 Human acceptance | Accepted | Project owner accepted GRP-004 / DEV-01 following successful final GitHub technical review. |

## Executed checks

### Final targeted review corrections (2026-12-06)

- `GRP_AIENGINE\\test-local.ps1 -ApiPort 8000 -WebPort 8082` - final run exit 0: 35 backend/API tests, 7 DB tests (including 2 live local PostgreSQL tests), UI typecheck, and 4 Playwright tests passed. The initial sandboxed attempt stopped at Playwright `spawn EPERM`; the same command passed with browser launch permitted.
- `GRP_DB\\scripts\\test-local-db-failfast.ps1` - exit 0: stale generated SQL was removed after failed derivation, Liquibase was not invoked, and injected failures after validate, update-sql, and update produced controlled errors.
- `GRP_DB\\scripts\\local-db.ps1 -Action verify`, `-Action preview`, and `-Action migrate` - each exit 0 against the guarded local Docker/PostgreSQL runtime. Liquibase validate found no errors, update-sql completed, and update reported zero pending changesets (three previously run).
- The local lifecycle commands reverified the immutable source checksum: `163ada722f51b7810469dfd91e1e66830bce6279b98e6c3dce12d4c0aca4df98`.

- `GRP_AIENGINE\\test-local.ps1 -ApiPort 8010 -WebPort 8083` - exit 0: 20 API/workflow tests, 4 actual PostgreSQL tests, TypeScript check, and 4 Playwright tests passed.
- `GRP_AIENGINE\\.venv\\Scripts\\python.exe -m pytest tests -p no:cacheprovider -q` - exit 0: 27 backend/repository tests passed.
- `GRP_DB\\scripts\\test-adoption.ps1` - exit 0: reference/candidate structural signatures matched before sync; only the immutable baseline was synchronized; later two changesets ran; repeat update, role readiness and least-privilege checks passed; disposable databases removed.
- `GRP_DB\\scripts\\test-schema-equivalence.ps1` - exit 0: changing `grp.tickets.description` from `text` to `varchar(100)` while preserving object counts was rejected before sync; no baseline history was recorded.
- `GRP_DB\\scripts\\test-baseline-atomicity.ps1` - exit 0: injected division-by-zero after prior baseline DDL rolled back all `grp` objects and wrote no changeset history.
- `GRP_DB\\scripts\\test-fresh-liquibase.ps1` - exit 0: fresh initialization, validate, and repeat update passed with 22 tables and 3 changesets.
- `GRP_DB\\scripts\\test-incompatible-schema.ps1` and `test-liquibase.ps1` - exit 0: unsafe preexisting schema rejected; rollback probe removed.
- `GRP_DB\\scripts\\local-db.ps1 -Action verify` and `-Action preview` - exit 0. Verified baseline SHA-256 remains `163ada722f51b7810469dfd91e1e66830bce6279b98e6c3dce12d4c0aca4df98`.
- `GRP_AIENGINE\\test-port-conflict.ps1 -ApiPort 8765` - exit 0: startup rejected a controlled occupied port without replacing ownership information or stopping the listener.
- `GRP_AIENGINE\\test-startup-migration-failure.ps1` - exit 0: a controlled migration-command exit code 17 stopped startup before either API or frontend process/PID file creation.
- `GRP_UI`: `npm ci`, `npm run typecheck`, `npx expo install --check`, `npm run e2e` (4 passed), `npm run web:build`, and `npx expo export --platform android` succeeded. `npm audit` reports 3 affected-package findings (two unique moderate advisories), 0 high/critical. The path is `expo@58.1.1` -> `@expo/cli` -> `@expo/fingerprint@0.22.0` -> `minimatch@10.2.6`, in Expo build/development tooling; no standalone runtime application path was found. The advisories are [GHSA-g3hv-75wg-m249](https://github.com/advisories/GHSA-g3hv-75wg-m249) (`>=7.0.0 <11.0.1`, globparts amplification DoS) and [GHSA-c859-jr93-m5j4](https://github.com/advisories/GHSA-c859-jr93-m5j4) (`>=7.4.0 <=11.0.7`, `escape()` matching discrepancy). npm suggests downgrading Expo to 52.0.49, a breaking change, so versions remain pinned; these advisories remain outstanding dependency maintenance items.
- `python scripts/verify_docs.py` and `python scripts/sync_context.py --check` passed. `git diff --check` passed in all three repositories (line-ending notices only).

## Runtime and limits

Existing default local services remain available; the override processes used for validation were stopped safely, with the PostgreSQL container and volume retained. Android device execution is deferred and accepted as non-blocking under AC-13. The npm advisories listed above remain outstanding dependency maintenance items. AC-18 is accepted by the project owner.
