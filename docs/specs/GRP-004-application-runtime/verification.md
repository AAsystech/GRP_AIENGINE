# GRP-004 / DEV-01 - Verification

Implementation status: local integration is implemented and verified, ready for project-owner review. Human acceptance (AC-18) remains pending.

| Criterion | Status | Evidence / limitation |
|---|---|---|
| AC-01 Python runtime | Pass | Python 3.12.14 pinned in `.python-version`; uv.lock frozen install succeeded; FastAPI starts. |
| AC-02 Backend API | Pass | `/health/live`, `/health/ready`, `/api/v1/runtime/status`, development-only `/api/v1/runtime/workflow`, preview alias, Swagger and OpenAPI operate. Status probes the real PostgreSQL schema and Liquibase history catalog. |
| AC-03 PostgreSQL runtime | Pass | Local PostgreSQL 17.6 Alpine; pg_trgm and pgcrypto verified. Bound to localhost at `127.0.0.1:55435` because 5433 was occupied. |
| AC-04 Baseline preservation | Pass | `baseline/schema.sql` is byte-for-byte source, SHA-256 `163ada722f51b7810469dfd91e1e66830bce6279b98e6c3dce12d4c0aca4df98`; local schema inventory: 22 tables, 3 views, 66 constraints, 12 explicit indexes. Provider/session-only transformations documented. |
| AC-05 Database integration | Pass | Four actual PostgreSQL checks cover baseline objects, extensions, role permissions, parameterized reads, and transaction commit/rollback behavior. |
| AC-06 Liquibase | Pass | Fresh update, validate, `update-sql` preview, repeat update, existing-baseline inventory verification, baseline-only `changelogSync --label-filter=baseline`, isolated rollback probe, and incompatible-schema rejection all succeeded. The adoption test verified 22 tables, 3 views, 66 constraints, 12 explicit indexes, 18 sequences and both extensions before sync; the incompatible fixture recorded no changeset and preserved its conflicting table. |
| AC-07 LangGraph | Pass | Compiled StateGraph with typed state, explicit transitions, deterministic mock provider, and structured validation. |
| AC-08 Workflow validation | Pass | English and Telugu workflow transport, invalid inputs, and malformed mock output handled by backend tests. No language quality is claimed. |
| AC-09 Frontend runtime | Pass | Expo SDK 58.1.1, Expo Router, React Native/Web, strict TypeScript 6.0.3; compatibility check, typecheck, web export and Android bundle export succeeded. |
| AC-10 Contract integration | Pass | Canonical OpenAPI generated from FastAPI; `swagger-typescript-api` 13.15.0 generates the UI types from that artifact. |
| AC-11 End-to-end integration | Pass | Playwright against live Expo, FastAPI/LangGraph and PostgreSQL: 3 passed (English, Telugu, backend outage UI). |
| AC-12 Failure handling | Pass | Database readiness outage and malformed provider responses are covered; UI displays a useful backend outage error. |
| AC-13 Mobile compatibility | Partial | Android JS bundle export succeeded. No emulator or authorized device was available, so device execution was not run. |
| AC-14 Reproducibility | Pass | Python/Node runtime pins, uv and npm lockfiles; `start-local.ps1`, `test-local.ps1`, `stop-local.ps1` executed. Clean `npm ci` succeeded. API port override was verified on 8001. Stop retained the PostgreSQL volume. |
| AC-15 Repository boundaries | Pass | DB schema/migrations in GRP_DB; API/runtime/OpenAPI in GRP_AIENGINE; UI in GRP_UI. |
| AC-16 Development safety | Pass | Synthetic-only localhost resources. No Neon/production access, external AI, cloud provisioning, or committed secrets. No commit, push, PR or merge. |
| AC-17 Existing verification | Pass | 21 standard-library tests passed; `verify_docs.py`, shared-context sync and `--check` passed; `git diff --check` passed in all repositories. |
| AC-18 Human acceptance | Pending | Owner review required; not self-accepted. |

## Executed checks

- `GRP_AIENGINE\\test-local.ps1` - exit 0: 14 backend tests, 4 DB tests, TypeScript check, and 3 Playwright tests passed.
- `GRP_DB\\scripts\\test-adoption.ps1` - exit 0: existing baseline inventory checked before syncing only the baseline-labeled changeset; future/app-grant changesets were not pre-marked; temporary database removed.
- `GRP_DB\\scripts\\test-liquibase.ps1` - exit 0: isolated migration and rollback probe verified.
- `GRP_DB\\scripts\\test-incompatible-schema.ps1` - exit 0: expected migration failure safely stopped without recording a changeset; disposable DB removed.
- `GRP_DB\\scripts\\local-db.ps1 -Action preview` - exit 0: Liquibase SQL preview produced successfully.
- `GRP_UI`: `npm ci`, `npm run api:generate`, `npm run typecheck`, `npx expo install --check`, `npm run e2e`, `npm run web:build`, and `npx expo export --platform android` succeeded.
- Existing GRP_AIENGINE unittest discovery: 21 passed. `python scripts/verify_docs.py` passed. `python scripts/sync_context.py --check` passed for 25 canonical files. All three `git diff --check` runs exited 0 (Git emitted line-ending notices only).
- `npm audit`: 3 moderate advisories, 0 high/critical. No forced overrides or audit bypasses were used.

## Runtime and limits

The workspace startup script launched the services and their probes returned ready: Expo `http://127.0.0.1:8081`, FastAPI `http://127.0.0.1:8000`, Swagger `http://127.0.0.1:8000/docs`, readiness `http://127.0.0.1:8000/health/ready`, PostgreSQL `127.0.0.1:55435`. The local services are left available for review. Android device execution remains untested. AC-18 awaits owner review.
