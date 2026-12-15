"""Regression tests for shared-context synchronization (standard library only)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import sync_context as sync  # noqa: E402


class SyncContextTests(unittest.TestCase):
    def setUp(self) -> None:
        (ROOT / ".tmp").mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=ROOT / ".tmp")
        self.addCleanup(self.temp.cleanup)
        self.workspace = Path(self.temp.name)
        self.assertNotEqual(self.workspace.parent.resolve(), ROOT.resolve())
        self.source = self.workspace / "GRP_AIENGINE"
        self.source.mkdir()
        for name in sync.ALLOWLIST:
            path = self.source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"canonical {name}\n", encoding="utf-8", newline="\n")
        for name in sync.DESTINATIONS:
            target = self.workspace / name
            target.mkdir()
            (target / "docs").mkdir()
        self.git_available = subprocess.run(["git", "--version"], capture_output=True).returncode == 0
        if self.git_available:
            self.git("init", "-q")
            self.git("config", "user.name", "GRP test")
            self.git("config", "user.email", "grp-test@example.invalid")
            self.git("add", "--", *sync.ALLOWLIST)
            self.git("commit", "-qm", "canonical context fixture")

    def git(self, *args: str) -> None:
        subprocess.run(["git", "-C", str(self.source), *args], check=True, capture_output=True)

    def run_sync(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "sync_context.py"), "--workspace", str(self.workspace), *args],
            capture_output=True, text=True,
        )

    def test_unrelated_commit_does_not_change_context_identity(self) -> None:
        self.assertEqual(self.run_sync().returncode, 0)
        before = json.loads((self.workspace / "GRP_UI/docs/shared/manifest.json").read_text())
        if not self.git_available:
            self.skipTest("git executable unavailable")
        (self.source / "unrelated.txt").write_text("unrelated\n", encoding="utf-8")
        self.git("add", "unrelated.txt")
        self.git("commit", "-qm", "unrelated repository change")
        result = self.run_sync("--check")
        after = json.loads((self.workspace / "GRP_UI/docs/shared/manifest.json").read_text())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(before["context_sha256"], after["context_sha256"])

    def test_uncommitted_canonical_change_changes_digest_and_provenance(self) -> None:
        self.assertEqual(self.run_sync().returncode, 0)
        file = self.source / sync.ALLOWLIST[0]
        file.write_text("edited before commit\n", encoding="utf-8")
        check = self.run_sync("--check")
        self.assertEqual(check.returncode, sync.EXIT_DRIFT)
        self.assertIn("canonical content identity differs", check.stderr)
        self.assertEqual(self.run_sync().returncode, 0)
        manifest = json.loads((self.workspace / "GRP_DB/docs/shared/manifest.json").read_text())
        self.assertIn(sync.ALLOWLIST[0], manifest["uncommitted_files"])
        self.assertEqual(manifest["source_state"], "uncommitted")

    def test_ignored_untracked_canonical_file_is_recorded_as_uncommitted(self) -> None:
        if not self.git_available:
            self.skipTest("git executable unavailable")
        name = sync.ALLOWLIST[0]
        self.git("rm", "--cached", "-q", name)
        (self.source / ".gitignore").write_text(f"/{name}\n", encoding="utf-8")
        self.git("add", ".gitignore")
        self.git("commit", "-qm", "ignore local canonical fixture")
        self.assertEqual(self.run_sync().returncode, 0)
        manifest = json.loads((self.workspace / "GRP_UI/docs/shared/manifest.json").read_text())
        self.assertEqual(manifest["source_state"], "uncommitted")
        self.assertIn(name, manifest["uncommitted_files"])

    def test_manifest_integrity_is_checked_independently_of_head(self) -> None:
        self.assertEqual(self.run_sync().returncode, 0)
        path = self.workspace / "GRP_DB/docs/shared/manifest.json"
        manifest = json.loads(path.read_text())
        manifest["source_revision"] = "0" * 40
        path.write_text(json.dumps(manifest), encoding="utf-8")
        result = self.run_sync("--check")
        self.assertEqual(result.returncode, sync.EXIT_DRIFT)
        self.assertIn("integrity_sha256 mismatch", result.stderr)

    def test_malformed_manifest_nested_fields_return_validation_error(self) -> None:
        self.assertEqual(self.run_sync().returncode, 0)
        path = self.workspace / "GRP_UI/docs/shared/manifest.json"
        base = json.loads(path.read_text())
        mutations = [
            lambda m: m.update(source_state=[]),
            lambda m: m.update(uncommitted_files=[{}]),
            lambda m: m.update(uncommitted_files="bad"),
            lambda m: m["files"].__setitem__(0, []),
            lambda m: m["files"].__setitem__(0, {"path": [], "sha256": "0" * 64, "bytes": 1}),
            lambda m: m["files"].__setitem__(0, {"path": sync.ALLOWLIST[0], "sha256": "0" * 64, "bytes": True}),
        ]
        for mutate in mutations:
            manifest = json.loads(json.dumps(base))
            mutate(manifest)
            path.write_text(json.dumps(manifest), encoding="utf-8")
            result = self.run_sync("--check")
            self.assertEqual(result.returncode, sync.EXIT_DRIFT)
            self.assertIn("manifest", result.stderr.lower())

    def test_line_endings_normalize_to_lf(self) -> None:
        a = sync.normalized_content(b"one\r\ntwo\rthree\n", "fixture")
        b = sync.normalized_content(b"one\ntwo\nthree\n", "fixture")
        self.assertEqual(a, b)
        self.assertEqual(a, b"one\ntwo\nthree\n")

    def test_check_mode_does_not_mutate(self) -> None:
        self.assertEqual(self.run_sync().returncode, 0)
        target = self.workspace / "GRP_UI/docs/shared/manifest.json"
        before = target.read_bytes(), target.stat().st_mtime_ns
        result = self.run_sync("--check")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(before, (target.read_bytes(), target.stat().st_mtime_ns))

    def test_unexpected_file_is_preserved_and_reported(self) -> None:
        unexpected = self.workspace / "GRP_UI/docs/shared/keep-me.txt"
        unexpected.parent.mkdir(parents=True, exist_ok=True)
        unexpected.write_text("preserve", encoding="utf-8")
        result = self.run_sync()
        self.assertEqual(result.returncode, sync.EXIT_UNEXPECTED)
        self.assertEqual(unexpected.read_text(), "preserve")

    def test_symlink_target_is_rejected_before_any_destination_write(self) -> None:
        external = self.workspace / "external"
        external.mkdir()
        sentinel = external / "sentinel"
        sentinel.write_text("unchanged", encoding="utf-8")
        shared = self.workspace / "GRP_DB/docs/shared"
        try:
            shared.symlink_to(external, target_is_directory=True)
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f"directory symlink unavailable: {exc}")
        result = self.run_sync()
        self.assertEqual(result.returncode, sync.EXIT_UNSAFE)
        self.assertEqual(sentinel.read_text(), "unchanged")
        self.assertFalse((self.workspace / "GRP_UI/docs/shared/context").exists())


if __name__ == "__main__":
    unittest.main()
