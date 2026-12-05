#!/usr/bin/env python3
"""Synchronize allowlisted GRP_AIENGINE context into the UI and DB repositories."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
from pathlib import Path, PurePosixPath

ALLOWLIST = (
    "AGENTS.md",
    "docs/architecture.md",
    "docs/security.md",
    "docs/conventions.md",
    "docs/glossary.md",
    "docs/engineering-playbook.md",
    "docs/requirements/requirements.md",
    "docs/requirements/requirements.csv",
    "docs/requirements/open-decisions.md",
    "docs/requirements/source-register.md",
    "docs/requirements/traceability.csv",
    "docs/requirements/uat-traceability.csv",
    "docs/adr/README.md",
    *(f"docs/adr/ADR-{n:03d}.md" for n in range(1, 13)),
)
DESTINATIONS = ("GRP_UI", "GRP_DB")
CONTEXT_DIR = PurePosixPath("docs/shared/context")
MANIFEST_PATH = PurePosixPath("docs/shared/manifest.json")
ALGORITHM = "sha256"
NORMALIZATION = "UTF-8 text; CRLF and CR normalize to LF"
REPARSE_POINT = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)

EXIT_OK = 0
EXIT_INPUT = 2
EXIT_DRIFT = 3
EXIT_UNEXPECTED = 4
EXIT_UNSAFE = 5
EXIT_IO = 6


class UnsafePathError(Exception):
    """A source or destination path contains a symlink/reparse point or escapes a repo."""


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_json(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def normalized_content(data: bytes, rel: str) -> bytes:
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"canonical file is not UTF-8 text: {rel}") from exc
    if "\x00" in text:
        raise ValueError(f"canonical file contains NUL byte: {rel}")
    return text.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")


def context_identity(files: dict[str, bytes]) -> tuple[list[dict], str]:
    entries = []
    for rel in ALLOWLIST:
        content = files[rel]
        entries.append({"path": rel, "sha256": digest(content), "bytes": len(content)})
    return entries, digest(canonical_json(entries))


def git_provenance(repo: Path) -> dict:
    try:
        rev = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "HEAD"],
            check=True, capture_output=True, text=True, timeout=5,
        ).stdout.strip()
        if not rev:
            raise subprocess.SubprocessError("empty HEAD")
        uncommitted = []
        for rel in ALLOWLIST:
            result = subprocess.run(
                ["git", "-C", str(repo), "status", "--porcelain", "--untracked-files=all", "--ignored=matching", "--", rel],
                check=True, capture_output=True, text=True, timeout=5,
            )
            if result.stdout.strip():
                uncommitted.append(rel)
        return {
            "source_revision": rev,
            "source_state": "uncommitted" if uncommitted else "clean",
            "uncommitted_files": sorted(uncommitted),
        }
    except (OSError, subprocess.SubprocessError):
        return {"source_revision": None, "source_state": "unavailable", "uncommitted_files": []}


def has_reparse_attribute(path: Path) -> bool:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    attributes = getattr(info, "st_file_attributes", 0)
    return stat.S_ISLNK(info.st_mode) or bool(attributes & REPARSE_POINT)


def _inside(root: Path, candidate: Path) -> bool:
    try:
        candidate.relative_to(root)
        return True
    except ValueError:
        return False


def safe_repo_root(path: Path) -> Path:
    if not path.exists() or not path.is_dir():
        raise FileNotFoundError(f"repository directory missing: {path}")
    if has_reparse_attribute(path):
        raise UnsafePathError(f"repository root is a symlink/reparse point: {path}")
    root = path.resolve(strict=True)
    return root


def safe_path(repo_root: Path, relative: str | PurePosixPath, *, leaf_kind: str = "any") -> Path:
    """Validate every existing component without following links and enforce repo containment."""
    rel = PurePosixPath(relative)
    if rel.is_absolute() or not rel.parts or any(part in ("", ".", "..") for part in rel.parts):
        raise UnsafePathError(f"unsafe relative path: {relative}")
    root = safe_repo_root(repo_root)
    current = root
    for index, part in enumerate(rel.parts):
        current = current / part
        exists = current.exists() or current.is_symlink()
        if exists:
            if has_reparse_attribute(current):
                raise UnsafePathError(f"symlink/reparse point in repository path: {current}")
            resolved = current.resolve(strict=True)
            if not _inside(root, resolved):
                raise UnsafePathError(f"path resolves outside repository: {current}")
            if index < len(rel.parts) - 1 and not resolved.is_dir():
                raise UnsafePathError(f"non-directory path component: {current}")
            current = resolved
    if leaf_kind == "file" and current.exists() and not current.is_file():
        raise UnsafePathError(f"expected regular file: {current}")
    if leaf_kind == "directory" and current.exists() and not current.is_dir():
        raise UnsafePathError(f"expected directory: {current}")
    resolved_leaf = current.resolve(strict=False)
    if not _inside(root, resolved_leaf):
        raise UnsafePathError(f"path resolves outside repository: {current}")
    return current


def load_canonical_files(source: Path) -> dict[str, bytes]:
    safe_repo_root(source)
    files = {}
    for rel in ALLOWLIST:
        path = safe_path(source, rel, leaf_kind="file")
        if not path.is_file():
            raise FileNotFoundError(f"missing canonical file: {rel}")
        files[rel] = normalized_content(path.read_bytes(), rel)
    return files


def make_manifest(source: Path, files: dict[str, bytes]) -> dict:
    entries, identity = context_identity(files)
    manifest = {
        "schema_version": 2,
        "canonical_repository": "GRP_AIENGINE",
        "digest_algorithm": ALGORITHM,
        "normalization": NORMALIZATION,
        "context_sha256": identity,
        "files": entries,
        **git_provenance(source),
    }
    manifest["integrity_sha256"] = digest(canonical_json(manifest))
    return manifest


def manifest_payload(manifest: dict) -> dict:
    return {key: value for key, value in manifest.items() if key != "integrity_sha256"}


def validate_manifest(manifest: object) -> tuple[dict | None, str | None]:
    if not isinstance(manifest, dict):
        return None, "manifest root must be a JSON object"
    required = {
        "schema_version", "canonical_repository", "digest_algorithm", "normalization",
        "context_sha256", "files", "source_revision", "source_state",
        "uncommitted_files", "integrity_sha256",
    }
    if set(manifest) != required:
        return None, "manifest fields do not match schema version 2"
    # Validate primitive types before comparisons, set membership, sorting, or hashing.
    if type(manifest["schema_version"]) is not int:
        return None, "schema_version must be an integer"
    for field in ("canonical_repository", "digest_algorithm", "normalization"):
        if not isinstance(manifest[field], str):
            return None, f"{field} must be a string"
    if manifest["schema_version"] != 2 or manifest["canonical_repository"] != "GRP_AIENGINE":
        return None, "unsupported manifest schema or canonical repository"
    if manifest["digest_algorithm"] != ALGORITHM or manifest["normalization"] != NORMALIZATION:
        return None, "unsupported digest algorithm or content normalization"
    if not isinstance(manifest["context_sha256"], str) or not re.fullmatch(r"[0-9a-f]{64}", manifest["context_sha256"]):
        return None, "invalid context_sha256"
    if not isinstance(manifest["files"], list):
        return None, "manifest files must be an array"
    expected_paths = list(ALLOWLIST)
    if any(not isinstance(item, dict) for item in manifest["files"]):
        return None, "manifest files must contain objects"
    actual_paths = [item.get("path") for item in manifest["files"]]
    if any(not isinstance(path, str) for path in actual_paths):
        return None, "manifest file paths must be strings"
    if actual_paths != expected_paths or len(actual_paths) != len(manifest["files"]):
        return None, "manifest file list is incomplete, duplicated, or out of canonical order"
    for item in manifest["files"]:
        if not isinstance(item.get("path"), str) or type(item.get("bytes")) is not int:
            return None, "manifest file path must be a string and bytes must be an integer"
        if set(item) != {"path", "sha256", "bytes"}:
            return None, "invalid manifest file entry"
        if not isinstance(item["sha256"], str) or not re.fullmatch(r"[0-9a-f]{64}", item["sha256"]):
            return None, f"invalid file digest: {item['path']}"
        if not isinstance(item["bytes"], int) or item["bytes"] < 0:
            return None, f"invalid byte count: {item['path']}"
    rev = manifest["source_revision"]
    if rev is not None and (not isinstance(rev, str) or not re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", rev)):
        return None, "invalid source_revision provenance"
    state = manifest["source_state"]
    uncommitted = manifest["uncommitted_files"]
    if not isinstance(state, str) or state not in {"clean", "uncommitted", "unavailable"}:
        return None, "source_state must be clean, uncommitted, or unavailable"
    if not isinstance(uncommitted, list) or any(not isinstance(item, str) for item in uncommitted):
        return None, "invalid source provenance state"
    if len(uncommitted) != len(set(uncommitted)) or uncommitted != sorted(uncommitted) or any(item not in ALLOWLIST for item in uncommitted):
        return None, "invalid uncommitted_files provenance"
    if state == "unavailable" and rev is not None:
        return None, "unavailable provenance cannot contain a revision"
    if state == "clean" and uncommitted:
        return None, "clean provenance cannot list uncommitted files"
    if state == "uncommitted" and not uncommitted:
        return None, "uncommitted provenance requires at least one path"
    integrity = manifest["integrity_sha256"]
    if not isinstance(integrity, str):
        return None, "integrity_sha256 must be a string"
    if not isinstance(integrity, str) or digest(canonical_json(manifest_payload(manifest))) != integrity:
        return None, "manifest integrity_sha256 mismatch"
    return manifest, None


def manifest_matches_context(manifest: dict, files: dict[str, bytes]) -> bool:
    entries, identity = context_identity(files)
    return manifest["context_sha256"] == identity and manifest["files"] == entries


def safe_inventory(repo: Path) -> tuple[list[str], list[str]]:
    """List shared-area files without traversing symlinks/reparse points."""
    shared = safe_path(repo, "docs/shared", leaf_kind="directory")
    if not shared.exists():
        return [], []
    files: list[str] = []
    unsafe: list[str] = []
    stack = [shared]
    while stack:
        folder = stack.pop()
        try:
            children = list(os.scandir(folder))
        except OSError as exc:
            raise OSError(f"cannot inventory {folder}: {exc}") from exc
        for child in children:
            path = Path(child.path)
            rel = path.relative_to(shared).as_posix()
            if has_reparse_attribute(path):
                unsafe.append(rel)
            elif child.is_dir(follow_symlinks=False):
                stack.append(path)
            elif child.is_file(follow_symlinks=False):
                files.append(rel)
            else:
                unsafe.append(rel)
    return sorted(files), sorted(unsafe)


def inspect_target(target: Path, files: dict[str, bytes]) -> list[str]:
    errors = []
    manifest_path = safe_path(target, MANIFEST_PATH, leaf_kind="file")
    try:
        raw_manifest = manifest_path.read_bytes()
        stored, error = validate_manifest(json.loads(raw_manifest.decode("utf-8")))
    except FileNotFoundError:
        stored, error = None, "manifest missing"
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        stored, error = None, f"manifest unreadable: {exc}"
    if error or stored is None:
        errors.append(f"{target.name}/docs/shared/manifest.json: {error}")
    elif not manifest_matches_context(stored, files):
        errors.append(f"{target.name}/docs/shared/manifest.json: canonical content identity differs")

    for rel, expected in files.items():
        path = safe_path(target, CONTEXT_DIR / rel, leaf_kind="file")
        try:
            actual = normalized_content(path.read_bytes(), rel)
        except FileNotFoundError:
            errors.append(f"missing generated file: {target.name}/docs/shared/context/{rel}")
            continue
        except (OSError, ValueError, UnsafePathError) as exc:
            errors.append(f"unreadable/unsafe generated file: {target.name}/docs/shared/context/{rel}: {exc}")
            continue
        if actual != expected:
            errors.append(f"generated file drift: {target.name}/docs/shared/context/{rel}")

    actual, unsafe = safe_inventory(target)
    if unsafe:
        raise UnsafePathError(f"unsafe link/reparse point under {target.name}/docs/shared: {', '.join(unsafe)}")
    expected = {f"context/{name}" for name in files} | {"manifest.json"}
    allowed = expected | {"README.md"}
    for extra in sorted(set(actual) - allowed):
        errors.append(f"unexpected file under {target.name}/docs/shared: {extra}")
    return errors


def prepare_targets(workspace: Path) -> list[Path]:
    targets = []
    for name in DESTINATIONS:
        target = workspace / name
        safe_repo_root(target)
        # Validate existing generated-directory components and resolved containment before any write.
        for rel in ("docs", "docs/shared", "docs/shared/context"):
            safe_path(target, rel, leaf_kind="directory")
        targets.append(target)
    # Fully inventory and reject unexpected/unsafe content in both repos before any writes.
    for target in targets:
        actual, unsafe = safe_inventory(target)
        if unsafe:
            raise UnsafePathError(f"unsafe link/reparse point under {target.name}/docs/shared: {', '.join(unsafe)}")
        allowed = {f"context/{rel}" for rel in ALLOWLIST} | {"manifest.json", "README.md"}
        extras = sorted(set(actual) - allowed)
        if extras:
            raise ValueError(f"unexpected files under {target.name}/docs/shared: {', '.join(extras)}")
        for rel in [*map(PurePosixPath, ALLOWLIST), MANIFEST_PATH]:
            safe_path(target, CONTEXT_DIR / rel if rel != MANIFEST_PATH else rel, leaf_kind="file")
    return targets


def create_directories(target: Path) -> None:
    safe_repo_root(target)
    directory_paths = ["docs", "docs/shared", "docs/shared/context"]
    for name in ALLOWLIST:
        parts = PurePosixPath(name).parts[:-1]
        parent = PurePosixPath("docs/shared/context")
        for part in parts:
            parent /= part
            directory_paths.append(parent.as_posix())
    for rel in dict.fromkeys(directory_paths):
        path = safe_path(target, rel, leaf_kind="directory")
        if not path.exists():
            path.mkdir()
        safe_path(target, rel, leaf_kind="directory")


def atomic_write(target: Path, relative: PurePosixPath, data: bytes) -> None:
    path = safe_path(target, relative, leaf_kind="file")
    if path.is_file() and path.read_bytes() == data:
        return
    parent_rel = PurePosixPath(*relative.parts[:-1])
    parent = safe_path(target, parent_rel, leaf_kind="directory")
    if not parent.exists():
        raise FileNotFoundError(f"destination directory was not prepared: {parent}")
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=parent)
    temp_path = Path(temp_name)
    try:
        safe_path(target, PurePosixPath(*relative.parts[:-1], temp_path.name), leaf_kind="file")
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        # Recheck parent containment immediately before replacement.
        safe_path(target, relative, leaf_kind="file")
        os.replace(temp_path, path)
    finally:
        try:
            os.close(fd)
        except OSError:
            pass
        try:
            if temp_path.exists() or temp_path.is_symlink():
                temp_path.unlink()
        except OSError:
            pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, help="workspace containing GRP_AIENGINE, GRP_UI and GRP_DB")
    parser.add_argument("--check", action="store_true", help="verify manifests and mirrors without changing files")
    args = parser.parse_args(argv)
    try:
        workspace = (args.workspace or Path(__file__).resolve().parents[2]).resolve(strict=True)
        source = workspace / "GRP_AIENGINE"
        safe_repo_root(source)
        source_files = load_canonical_files(source)
        targets = prepare_targets(workspace)
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return EXIT_INPUT
    except UnsafePathError as exc:
        print(f"UNSAFE PATH: {exc}", file=sys.stderr)
        return EXIT_UNSAFE
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return EXIT_UNEXPECTED
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return EXIT_IO

    if args.check:
        errors = []
        for target in targets:
            try:
                errors.extend(inspect_target(target, source_files))
            except UnsafePathError as exc:
                print(f"UNSAFE PATH: {exc}", file=sys.stderr)
                return EXIT_UNSAFE
            except OSError as exc:
                print(f"ERROR: {exc}", file=sys.stderr)
                return EXIT_IO
        if errors:
            for error in errors:
                print(f"DRIFT: {error}", file=sys.stderr)
            return EXIT_DRIFT
        print(f"OK: {len(source_files)} canonical context files match both mirrors; check mode made no changes.")
        return EXIT_OK

    # Manifest provenance is captured at sync time but is excluded from context identity.
    manifest = make_manifest(source, source_files)
    manifest_bytes = canonical_json(manifest)
    try:
        # Preflight both destinations and all output paths before creating directories/writing.
        targets = prepare_targets(workspace)
        for target in targets:
            create_directories(target)
        for target in targets:
            for rel, content in source_files.items():
                atomic_write(target, CONTEXT_DIR / rel, content)
            atomic_write(target, MANIFEST_PATH, manifest_bytes)
        errors = []
        for target in targets:
            errors.extend(inspect_target(target, source_files))
    except UnsafePathError as exc:
        print(f"UNSAFE PATH: {exc}", file=sys.stderr)
        return EXIT_UNSAFE
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return EXIT_UNEXPECTED
    except OSError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return EXIT_IO
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return EXIT_DRIFT
    print(f"OK: synchronized {len(source_files)} canonical context files to {len(targets)} repositories.")
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
