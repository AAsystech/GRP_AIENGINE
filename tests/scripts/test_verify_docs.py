"""Regression tests for exact requirement and traceability identifier checks."""
from __future__ import annotations

import csv
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import verify_docs as verify  # noqa: E402


def write_csv(path: Path, fields: list[str], rows: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


class VerifyDocsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.assertNotEqual(Path(self.temp.name).parent.resolve(), ROOT.resolve())
        self.path = Path(self.temp.name) / "requirements.csv"

    def requirements(self) -> list[dict[str, str]]:
        rows = []
        for source_id in sorted(verify.EXPECTED_SOURCE_IDS):
            prefix = source_id.split("-", 1)[0]
            rows.append({
                "source_id": source_id,
                "source_type": verify.SOURCE_TYPES[prefix][0],
                "source_text": f"Requirement {source_id}",
                "priority": "Must" if prefix == "FR" else "",
                "source_section": "Fixture",
                "pdf_page": "1",
                "authority_status": "Source transcription; approval pending",
            })
        return rows

    def test_complete_expected_set_passes(self) -> None:
        rows = self.requirements()
        write_csv(self.path, sorted(verify.REQUIREMENT_COLUMNS), rows)
        self.assertEqual(verify.validate_requirements_csv(self.path), [])

    def test_missing_identifier_fails_even_when_row_count_is_preserved(self) -> None:
        rows = self.requirements()
        rows[1]["source_id"] = rows[0]["source_id"]
        write_csv(self.path, sorted(verify.REQUIREMENT_COLUMNS), rows)
        issues = verify.validate_requirements_csv(self.path)
        self.assertTrue(any("duplicate IDs" in issue for issue in issues))
        self.assertTrue(any("identifier set mismatch" in issue and "missing=" in issue for issue in issues))

    def test_unexpected_identifier_fails(self) -> None:
        rows = self.requirements()
        rows[0]["source_id"] = "FR-999"
        write_csv(self.path, sorted(verify.REQUIREMENT_COLUMNS), rows)
        issues = verify.validate_requirements_csv(self.path)
        self.assertTrue(any("identifier set mismatch" in issue and "extra=" in issue for issue in issues))

    def test_duplicate_identifier_fails(self) -> None:
        rows = self.requirements()
        rows[-1]["source_id"] = rows[0]["source_id"]
        write_csv(self.path, sorted(verify.REQUIREMENT_COLUMNS), rows)
        self.assertTrue(any("duplicate IDs" in issue for issue in verify.validate_requirements_csv(self.path)))

    def test_expected_functional_requirement_range_is_exact(self) -> None:
        fr_ids = {item for item in verify.EXPECTED_SOURCE_IDS if item.startswith("FR-")}
        self.assertEqual(fr_ids, {f"FR-{number:03d}" for number in range(1, 209)})
        bo_ids = {item for item in verify.EXPECTED_SOURCE_IDS if item.startswith("BO-")}
        self.assertEqual(bo_ids, {f"BO-{number:02d}" for number in range(1, 17)})

    def test_missing_acceptance_criterion_coverage_is_reported(self) -> None:
        trace = self.path.with_name("trace.csv")
        rows = [{"source_id": "BO-01", "implementation_acceptance_criteria": "AC-I01",
                 "implementation_task": "T-01", "source_artifact": "docs/source.md",
                 "evidence_artifact": "docs/evidence.md", "evidence_status": "verified"}]
        write_csv(trace, list(rows[0]), rows)
        workspace = self.path.parent
        (workspace / "docs").mkdir(exist_ok=True)
        (workspace / "docs/source.md").write_text("source")
        (workspace / "docs/evidence.md").write_text("evidence")
        spec = workspace / "spec.md"
        spec.write_text("\n".join(f"- **AC-I{i:02d}**: defined" for i in range(1, 11)))
        tasks = workspace / "tasks.md"
        tasks.write_text("\n".join(f"| T-{i:02d} | task" for i in range(1, 16)))
        issues = verify.validate_trace_coverage(workspace, trace, spec, tasks)
        self.assertTrue(any("acceptance criterion trace coverage" in issue for issue in issues))

    def test_missing_implementation_task_coverage_is_reported(self) -> None:
        trace = self.path.with_name("trace.csv")
        rows = [{"source_id": "BO-01", "implementation_acceptance_criteria": "AC-I01",
                 "implementation_task": "T-01", "source_artifact": "docs/source.md",
                 "evidence_artifact": "docs/evidence.md", "evidence_status": "verified"}]
        write_csv(trace, list(rows[0]), rows)
        workspace = self.path.parent
        (workspace / "docs").mkdir(exist_ok=True)
        (workspace / "docs/source.md").write_text("source")
        (workspace / "docs/evidence.md").write_text("evidence")
        spec = workspace / "spec.md"
        spec.write_text("\n".join(f"- **AC-I{i:02d}**: defined" for i in range(1, 11)))
        tasks = workspace / "tasks.md"
        tasks.write_text("\n".join(f"| T-{i:02d} | task" for i in range(1, 16)))
        issues = verify.validate_trace_coverage(workspace, trace, spec, tasks)
        self.assertTrue(any("implementation task trace coverage" in issue for issue in issues))

    def test_invalid_claimed_evidence_reference_fails(self) -> None:
        trace = self.path.with_name("trace.csv")
        row = {"source_id": "BO-01", "implementation_acceptance_criteria": "AC-I01",
               "implementation_task": "T-01", "source_artifact": "docs/source.md",
               "evidence_artifact": "docs/missing.md", "evidence_status": "verified"}
        write_csv(trace, list(row), [row])
        workspace = self.path.parent
        (workspace / "docs").mkdir(exist_ok=True)
        (workspace / "docs/source.md").write_text("source")
        spec = workspace / "spec.md"
        spec.write_text("\n".join(f"- **AC-I{i:02d}**: defined" for i in range(1, 11)))
        tasks = workspace / "tasks.md"
        tasks.write_text("\n".join(f"| T-{i:02d} | task" for i in range(1, 16)))
        self.assertTrue(any("missing artifact" in issue for issue in
                            verify.validate_trace_coverage(workspace, trace, spec, tasks)))

    def test_only_classified_legacy_uat_marker_is_retained_as_unverified(self) -> None:
        trace = self.path.with_name("trace.csv")
        row = {"source_id": "UAT-01", "engineering_requirement_refs": "REQ-001-01",
               "implementation_acceptance_criteria": "AC-I01", "implementation_task": "T-01",
               "source_artifact": verify.UNAVAILABLE_HISTORICAL_SOURCE,
               "evidence_artifact": "docs/evidence.md", "evidence_status": "Proposed/not run"}
        write_csv(trace, list(row), [row])
        workspace = self.path.parent
        (workspace / "docs").mkdir(exist_ok=True)
        (workspace / "docs/evidence.md").write_text("synthetic evidence marker")
        spec = workspace / "spec.md"
        spec.write_text("\n".join(f"- **AC-I{i:02d}**: defined" for i in range(1, 11)))
        tasks = workspace / "tasks.md"
        tasks.write_text("\n".join(f"| T-{i:02d} | task" for i in range(1, 16)))
        issues = verify.validate_trace_coverage(workspace, trace, spec, tasks)
        self.assertFalse(any(verify.UNAVAILABLE_HISTORICAL_SOURCE in issue and "missing artifact" in issue
                             for issue in issues))

    def test_original_external_path_is_not_treated_as_available(self) -> None:
        trace = self.path.with_name("trace.csv")
        row = {"source_id": "BO-01", "engineering_requirement_refs": "REQ-001-01",
               "implementation_acceptance_criteria": "AC-I01", "implementation_task": "T-01",
               "source_artifact": "GRP_foundation_review/traceability.csv",
               "evidence_artifact": "docs/evidence.md", "evidence_status": "verified"}
        write_csv(trace, list(row), [row])
        workspace = self.path.parent
        (workspace / "docs").mkdir(exist_ok=True)
        (workspace / "docs/evidence.md").write_text("synthetic evidence marker")
        spec = workspace / "spec.md"
        spec.write_text("\n".join(f"- **AC-I{i:02d}**: defined" for i in range(1, 11)))
        tasks = workspace / "tasks.md"
        tasks.write_text("\n".join(f"| T-{i:02d} | task" for i in range(1, 16)))
        issues = verify.validate_trace_coverage(workspace, trace, spec, tasks)
        self.assertTrue(any("missing artifact" in issue and "GRP_foundation_review/traceability.csv" in issue
                            for issue in issues))

    def test_historical_unavailable_marker_is_rejected_for_non_uat_rows(self) -> None:
        trace = self.path.with_name("trace.csv")
        row = {"source_id": "BO-01", "engineering_requirement_refs": "REQ-001-01",
               "implementation_acceptance_criteria": "AC-I01", "implementation_task": "T-01",
               "source_artifact": verify.UNAVAILABLE_HISTORICAL_SOURCE,
               "evidence_artifact": "docs/evidence.md", "evidence_status": "verified"}
        write_csv(trace, list(row), [row])
        workspace = self.path.parent
        (workspace / "docs").mkdir(exist_ok=True)
        (workspace / "docs/evidence.md").write_text("synthetic evidence marker")
        spec = workspace / "spec.md"
        spec.write_text("\n".join(f"- **AC-I{i:02d}**: defined" for i in range(1, 11)))
        tasks = workspace / "tasks.md"
        tasks.write_text("\n".join(f"| T-{i:02d} | task" for i in range(1, 16)))
        issues = verify.validate_trace_coverage(workspace, trace, spec, tasks)
        self.assertTrue(any("missing artifact" in issue and verify.UNAVAILABLE_HISTORICAL_SOURCE in issue
                            for issue in issues))

    def test_mandatory_template_missing_or_empty_fails(self) -> None:
        repo = Path(self.temp.name) / "GRP_AIENGINE"
        (repo / "docs/templates").mkdir(parents=True)
        (repo / "docs/templates/spec.md").write_text(" ")
        issues = verify.nonempty_file_issues(repo, ["docs/templates/spec.md", "docs/templates/tasks.md"])
        self.assertEqual(len(issues), 2)

    def test_missing_specification_and_task_definitions_fail(self) -> None:
        workspace = Path(self.temp.name)
        trace = workspace / "trace.csv"
        write_csv(trace, ["source_id"], [])
        spec, tasks = workspace / "spec.md", workspace / "tasks.md"
        spec.write_text("No AC definitions")
        tasks.write_text("No task definitions")
        issues = verify.validate_trace_coverage(workspace, trace, spec, tasks)
        self.assertTrue(any("spec implementation acceptance criteria" in issue for issue in issues))
        self.assertTrue(any("task definitions" in issue for issue in issues))

    def test_missing_original_documents_are_explicitly_skipped(self) -> None:
        register = self.path.with_name("register.md")
        register.write_text("| `_reference/original.pdf` | PDF | N/A | N/A | 3 | `" + "0"*64 + "` | source |\n")
        state, issues = verify.verify_source_checksums(Path(self.temp.name), register)
        self.assertEqual((state, issues), ("SKIPPED", []))

    def test_incorrect_original_source_checksum_fails(self) -> None:
        workspace = Path(self.temp.name)
        (workspace / "_reference").mkdir()
        (workspace / "_reference/original.pdf").write_bytes(b"abc")
        register = workspace / "register.md"
        register.write_text("| `_reference/original.pdf` | PDF | N/A | N/A | 3 | `" + "0"*64 + "` | source |\n")
        state, issues = verify.verify_source_checksums(workspace, register)
        self.assertEqual(state, "FAILED")
        self.assertTrue(any("SHA-256 mismatch" in issue for issue in issues))


if __name__ == "__main__":
    unittest.main()
