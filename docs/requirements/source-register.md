# Source register and provenance

The original `_reference/GRP_BRD.pdf` is authoritative. `GRP_BRD_readable.txt` is a searchable companion extraction from that PDF; use the PDF for visual content or discrepancies. The BRD is v1.0, dated November 29, 2026, draft for business review. Its section 34 approval table shows eight pending stakeholders. Section 31 says 0 of 25 BA decisions reviewed.

The BRD text calls itself 47 pages. It includes PDF page-boundary markers. Counts below distinguish decoded source text lines from normalized line counts rather than implying page count.

| Source | Encoding | Original physical lines (decoded) | Normalized LF logical lines | Bytes | SHA-256 of original bytes | Authority/status |
|---|---:|---:|---:|---:|---|---|
| `_reference/GRP_BRD.pdf` | PDF | N/A | N/A | 1278472 | `5d8724cfcdb863fc126e1be16a5ceeed6b8921596268d4ad2e0e30626ec1c059` | Authoritative source; v1.0 draft for business review |
| `_reference/GRP_BRD_readable.txt` | UTF-8 / LF | 1751 | 1751 | 106647 | `0be177978f930867fcbb5f747e24a0c589dc4a32247e1c105ea88dc7a3465cf9` | Companion extraction; draft, PDF controls |
| `_reference/schema.sql` | UTF-16 BOM / CRLF | 1360 | 1360 | 75478 | `9e1a273c6d7355522f60b97ca818a02814fa8a8cfbc251d2127b632fe27bc9e4` | Existing schema-only dump; not approved migration/policy |
| `schema_neon_production.sql` (workspace artifact; adopted as `GRP_DB/baseline/schema.sql`) | UTF-8 | 1537 | 1537 | 43073 | `163ada722f51b7810469dfd91e1e66830bce6279b98e6c3dce12d4c0aca4df98` | Owner-approved sole starting baseline for future DB development; schema only; earlier source entry retained as historical |

Original physical line counts were measured after decoding while preserving source line endings (UTF-8 companion uses LF; UTF-16 SQL uses CRLF). Normalized LF line counts are measured after newline conversion; they happen to match the physical counts here. PDF has no text line count. Byte counts and SHA-256 values are over unmodified original bytes. The SQL has 20 CREATE TABLE statements, two CREATE EXTENSION statements, 9 constraints declared inline within table definitions and 52 separate ALTER TABLE ADD CONSTRAINT statements. These counts are distinct; 52 is not the total constraint count.

Historical source note: the earlier `_reference/schema.sql` remains documented above with its original checksum and facts. It is superseded for GRP-004 development and is not reconciled with the currently approved baseline. The approved source is verified in `GRP_DB/baseline/schema.sql`; only its local disposable PostgreSQL derivation is used for development. Do not infer government policy from database defaults or enums.

Historical external UAT provenance: the pre-existing UAT source mappings cited `GRP_foundation_review/traceability.csv`, which is unavailable in this workspace and the three local repositories. No checksum or source-content verification is claimed. In `traceability.csv`, UAT-01 through UAT-25 retain that provenance as `UNAVAILABLE_HISTORICAL:GRP_foundation_review/traceability.csv`; the verifier recognizes this explicit marker without resolving an external path. The marker is permitted only for those UAT rows. No replacement source is claimed, and all other missing source/evidence artifacts remain errors.

## Evidence classification
- **Draft source requirement:** stated in the BRD, not formally approved by BRD signatories.
- **Owner-approved technical direction:** overall direction of ADR-001–012, approval dated 2026-11-29; validation/policy/security/cloud/provider work stays pending.
- **Illustration/example:** BRD example values, proposed workflows, starter architecture recommendations or schema defaults; not binding policy.
- **Open business decision:** D-01 through D-25; no answer is inferred.
- **Verification evidence:** generated only when a check is actually run; source UAT scenarios remain proposed and not run.
