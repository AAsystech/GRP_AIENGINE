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
        self.path = Path(self.temp.name) / "requirements.csv"

    def tearDown(self) -> None:
        self.temp.cleanup()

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


if __name__ == "__main__":
    unittest.main()
