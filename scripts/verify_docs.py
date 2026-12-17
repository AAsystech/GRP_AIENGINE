#!/usr/bin/env python3
"""Read-only structural and traceability checks for the GRP repository foundation."""
from __future__ import annotations

import argparse
import csv
import hashlib
import re
import subprocess
import sys
from pathlib import Path

REQUIRED_ROOT = {
    "GRP_AIENGINE": [
        "AGENTS.md", "CLAUDE.md", ".github/copilot-instructions.md",
        ".github/pull_request_template.md", ".github/CODEOWNERS.example", ".gitignore",
        "docs/architecture.md", "docs/system-architecture.md", "docs/security.md",
        "docs/ai/langgraph-development.md",
        "docs/conventions.md", "docs/glossary.md", "docs/engineering-playbook.md",
        "docs/requirements/requirements.csv", "docs/requirements/traceability.csv",
        "docs/requirements/uat-traceability.csv", "docs/requirements/source-register.md",
        "docs/requirements/open-decisions.md", "docs/runbooks/onboarding.md",
        "scripts/sync_context.py", "scripts/verify_docs.py",
        "docs/specs/GRP-001-repository-foundation/spec.md",
        "docs/specs/GRP-001-repository-foundation/plan.md",
        "docs/specs/GRP-001-repository-foundation/tasks.md",
        "docs/specs/GRP-001-repository-foundation/verification.md",
        "docs/templates/spec.md", "docs/templates/plan.md", "docs/templates/tasks.md",
        "docs/templates/adr.md", "docs/templates/policy-decision.md", "docs/templates/eval-case.json",
        "docs/commands/README.md", "docs/agents/README.md", "docs/runbooks/README.md",
        "docs/runbooks/shared-context.md", "tests/scripts/test_sync_context.py",
        "tests/scripts/test_verify_docs.py",
        ".claude/commands/context.md", ".claude/commands/specify.md", ".claude/commands/plan.md",
        ".claude/commands/test-first.md", ".claude/commands/implement-task.md", ".claude/commands/verify.md",
        ".claude/commands/review.md", ".claude/commands/handoff.md", ".claude/commands/learn.md",
        ".claude/agents/spec-analyst.md", ".claude/agents/architecture-reviewer.md",
        ".claude/agents/security-reviewer.md", ".claude/agents/verification-reviewer.md",
    ],
    "GRP_UI": [
        "AGENTS.md", "CLAUDE.md", ".github/copilot-instructions.md",
        ".github/pull_request_template.md", ".github/CODEOWNERS.example", ".gitignore",
        "docs/architecture.md", "docs/security.md", "docs/conventions.md",
        "docs/glossary.md", "docs/shared/manifest.json", "docs/shared/context/AGENTS.md",
    ],
    "GRP_DB": [
        "AGENTS.md", "CLAUDE.md", ".github/copilot-instructions.md",
        ".github/pull_request_template.md", ".github/CODEOWNERS.example", ".gitignore",
        "docs/architecture.md", "docs/security.md", "docs/conventions.md",
        "docs/glossary.md", "docs/schema-source/README.md",
        "docs/shared/manifest.json", "docs/shared/context/AGENTS.md",
    ],
}

SOURCE_TYPES = {
    "BO": ("Business objective", 2, 16),
    "FR": ("Functional requirement", 3, 208),
    "BR": ("Business rule", 3, 30),
    "BQR": ("Business quality requirement", 2, 15),
    "UC": ("Use case", 2, 35),
    "D": ("Open business decision", 2, 25),
}
EXPECTED_SOURCE_IDS = {
    f"{prefix}-{number:0{width}d}"
    for prefix, (_, width, count) in SOURCE_TYPES.items()
    for number in range(1, count + 1)
}
EXPECTED_UAT_IDS = {f"UAT-{number:02d}" for number in range(1, 26)}
# Explicit in-repository provenance marker for a historical source unavailable
# to this workspace. It is accepted only on the original UAT source rows; the
# verifier never attempts to resolve it as a filesystem path.
UNAVAILABLE_HISTORICAL_SOURCE = "UNAVAILABLE_HISTORICAL:GRP_foundation_review/traceability.csv"
UNAVAILABLE_HISTORICAL_SOURCE_IDS = EXPECTED_UAT_IDS
EXPECTED_ENGINEERING_IDS = {f"REQ-001-{number:02d}" for number in range(1, 15)}
EXPECTED_TRACE_IDS = EXPECTED_SOURCE_IDS | EXPECTED_UAT_IDS | EXPECTED_ENGINEERING_IDS
EXPECTED_AC_IDS = {f"AC-I{number:02d}" for number in range(1, 11)}
EXPECTED_TASK_IDS = {f"T-{number:02d}" for number in range(1, 16)}

REQUIREMENT_COLUMNS = {
    "source_id", "source_type", "source_text", "priority", "source_section",
    "pdf_page", "authority_status",
}
TRACE_COLUMNS = {
    "source_id", "source_type", "business_requirement_refs",
    "engineering_requirement_refs", "implementation_acceptance_criteria",
    "implementation_task", "source_artifact", "evidence_artifact", "evidence_status",
}
UAT_COLUMNS = {
    "uat_id", "scenario", "module", "candidate_business_refs",
    "proposed_verification", "status", "engineering_requirements",
    "implementation_ac", "task", "execution_evidence",
}


def read_csv(path: Path, required_columns: set[str]) -> tuple[list[dict[str, str]], list[str]]:
    issues = []
    try:
        with path.open(encoding="utf-8", newline="") as stream:
            reader = csv.DictReader(stream)
            columns = set(reader.fieldnames or [])
            missing = required_columns - columns
            if missing:
                issues.append(f"{path}: missing columns: {', '.join(sorted(missing))}")
            rows = list(reader)
    except (OSError, UnicodeError, csv.Error) as exc:
        return [], [f"{path}: cannot read CSV: {exc}"]
    return rows, issues


def duplicate_ids(values: list[str]) -> set[str]:
    seen = set()
    duplicates = set()
    for value in values:
        if value in seen:
            duplicates.add(value)
        seen.add(value)
    return duplicates


def exact_set_issue(label: str, actual: set[str], expected: set[str]) -> list[str]:
    if actual == expected:
        return []
    missing = sorted(expected - actual)
    extra = sorted(actual - expected)
    return [f"{label} identifier set mismatch; missing={missing[:12]} extra={extra[:12]}"]


def validate_requirements_csv(path: Path) -> list[str]:
    rows, issues = read_csv(path, REQUIREMENT_COLUMNS)
    if issues:
        return issues
    ids = [row.get("source_id", "") for row in rows]
    duplicates = duplicate_ids(ids)
    if duplicates:
        issues.append(f"requirements.csv has duplicate IDs: {sorted(duplicates)[:12]}")
    issues.extend(exact_set_issue("requirements.csv", set(ids), EXPECTED_SOURCE_IDS))
    if len(rows) != len(EXPECTED_SOURCE_IDS):
        issues.append(f"requirements.csv row count must be {len(EXPECTED_SOURCE_IDS)}, found {len(rows)}")
    prefix_type = {prefix: info[0] for prefix, info in SOURCE_TYPES.items()}
    for row in rows:
        sid = row.get("source_id", "")
        prefix = sid.split("-", 1)[0]
        if row.get("source_type") != prefix_type.get(prefix):
            issues.append(f"requirements.csv type mismatch for {sid}")
        if not row.get("source_text", "").strip():
            issues.append(f"requirements.csv source_text is empty for {sid}")
        if prefix == "FR" and row.get("priority") not in {"Must", "Should", "Could"}:
            issues.append(f"requirements.csv has invalid FR priority for {sid}")
        if prefix != "FR" and row.get("priority", "").strip():
            issues.append(f"requirements.csv has unexpected priority for {sid}")
        if not row.get("authority_status", "").strip():
            issues.append(f"requirements.csv authority_status is empty for {sid}")
    return issues


def validate_uat_csv(path: Path) -> list[str]:
    rows, issues = read_csv(path, UAT_COLUMNS)
    if issues:
        return issues
    ids = [row.get("uat_id", "") for row in rows]
    duplicates = duplicate_ids(ids)
    if duplicates:
        issues.append(f"uat-traceability.csv has duplicate IDs: {sorted(duplicates)}")
    issues.extend(exact_set_issue("uat-traceability.csv", set(ids), EXPECTED_UAT_IDS))
    if len(rows) != len(EXPECTED_UAT_IDS):
        issues.append(f"uat-traceability.csv row count must be 25, found {len(rows)}")
    for row in rows:
        uid = row.get("uat_id", "")
        for field in ("scenario", "module", "candidate_business_refs", "proposed_verification", "execution_evidence"):
            if not row.get(field, "").strip():
                issues.append(f"uat-traceability.csv {field} is empty for {uid}")
        if row.get("status") != "Proposed/not run; candidate links pending BA reconciliation":
            issues.append(f"UAT status must remain proposed/not run for {uid}")
        if row.get("execution_evidence") != "Not executed":
            issues.append(f"UAT execution evidence must state Not executed for {uid}")
    return issues


def validate_traceability_csv(path: Path) -> list[str]:
    rows, issues = read_csv(path, TRACE_COLUMNS)
    if issues:
        return issues
    ids = [row.get("source_id", "") for row in rows]
    duplicates = duplicate_ids(ids)
    if duplicates:
        issues.append(f"traceability.csv has duplicate IDs: {sorted(duplicates)[:12]}")
    issues.extend(exact_set_issue("traceability.csv", set(ids), EXPECTED_TRACE_IDS))
    if len(rows) != len(EXPECTED_TRACE_IDS):
        issues.append(f"traceability.csv row count must be {len(EXPECTED_TRACE_IDS)}, found {len(rows)}")

    known_req = EXPECTED_ENGINEERING_IDS
    prefix_types = {prefix: item[0] for prefix, item in SOURCE_TYPES.items()}
    known_source_type = set(prefix_types.values()) | {"UAT scenario", "GRP-001 engineering requirement"}
    for row in rows:
        sid = row.get("source_id", "")
        if not row.get("source_type", "").strip() or row["source_type"] not in known_source_type:
            issues.append(f"traceability.csv source_type invalid for {sid}")
        if sid in EXPECTED_SOURCE_IDS:
            prefix = sid.split("-", 1)[0]
            if row.get("source_type") != prefix_types[prefix] or row.get("business_requirement_refs") != sid:
                issues.append(f"traceability.csv source mapping mismatch for {sid}")
        elif sid in EXPECTED_UAT_IDS and row.get("source_type") != "UAT scenario":
            issues.append(f"traceability.csv type mismatch for {sid}")
        elif sid in EXPECTED_ENGINEERING_IDS and row.get("source_type") != "GRP-001 engineering requirement":
            issues.append(f"traceability.csv type mismatch for {sid}")

        for field in ("business_requirement_refs", "engineering_requirement_refs",
                      "implementation_acceptance_criteria", "implementation_task",
                      "source_artifact", "evidence_artifact", "evidence_status"):
            if not row.get(field, "").strip():
                issues.append(f"traceability.csv {field} is empty for {sid}")

        req_refs = set(re.findall(r"\bREQ-001-\d{2}\b", row.get("engineering_requirement_refs", "")))
        ac_refs = set(re.findall(r"\bAC-I\d{2}\b", row.get("implementation_acceptance_criteria", "")))
        task_refs = set(re.findall(r"\bT-\d{2}\b", row.get("implementation_task", "")))
        if not req_refs or not req_refs <= known_req:
            issues.append(f"traceability.csv has unknown/missing engineering requirement refs for {sid}")
        if not ac_refs or not ac_refs <= EXPECTED_AC_IDS:
            issues.append(f"traceability.csv has unknown/missing implementation AC refs for {sid}")
        if not task_refs or not task_refs <= EXPECTED_TASK_IDS:
            issues.append(f"traceability.csv has unknown/missing task refs for {sid}")
        if sid in EXPECTED_ENGINEERING_IDS and row.get("engineering_requirement_refs") != sid:
            issues.append(f"engineering trace row must reference itself: {sid}")
    return issues


def check_links(repo: Path) -> list[str]:
    issues = []
    pattern = re.compile(r"\[[^\]]*\]\(([^)]+)\)")
    listed = subprocess.run(
        ["git", "-C", str(repo), "ls-files", "--cached", "--others", "--exclude-standard", "--", "*.md"],
        capture_output=True,
        text=True,
        check=False,
    )
    markdown_files = (
        [repo / item for item in listed.stdout.splitlines()]
        if listed.returncode == 0
        else list(repo.rglob("*.md"))
    )
    for md in markdown_files:
        if ".git" in md.parts:
            continue
        try:
            text = md.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            issues.append(f"cannot read UTF-8 Markdown {md.relative_to(repo)}: {exc}")
            continue
        for raw in pattern.findall(text):
            link = raw.strip().split()[0].strip("<>")
            if not link or link.startswith(("https://", "http://", "mailto:", "#")):
                continue
            target_text = link.split("#", 1)[0]
            if not target_text:
                continue
            target = (md.parent / target_text).resolve()
            if not target.exists():
                issues.append(f"broken relative link {md.relative_to(repo)} -> {link}")
    return issues


def task_identifier_issues(path: Path) -> list[str]:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        return [f"cannot read task checklist: {exc}"]
    table_ids = re.findall(r"(?m)^\|\s*(T-\d{2})\s", text)
    issues = exact_set_issue("task checklist", set(table_ids), EXPECTED_TASK_IDS)
    if len(table_ids) != len(EXPECTED_TASK_IDS):
        issues.append(f"task checklist must contain exactly 15 task rows, found {len(table_ids)}")
    return issues


def nonempty_file_issues(repo: Path, paths: list[str]) -> list[str]:
    issues = []
    for rel in paths:
        path = repo / rel
        try:
            if not path.is_file() or not path.read_text(encoding="utf-8").strip():
                issues.append(f"mandatory documentation missing or empty: {repo.name}/{rel}")
        except (OSError, UnicodeError) as exc:
            issues.append(f"mandatory documentation unreadable: {repo.name}/{rel}: {exc}")
    return issues


def validate_trace_coverage(workspace: Path, trace_path: Path, spec_path: Path, tasks_path: Path) -> list[str]:
    issues = []
    try:
        with trace_path.open(encoding="utf-8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        spec = spec_path.read_text(encoding="utf-8")
        tasks = tasks_path.read_text(encoding="utf-8")
    except (OSError, UnicodeError, csv.Error) as exc:
        return [f"cannot validate traceability definitions: {exc}"]
    defined_req = set(re.findall(r"(?m)^\|\s*(REQ-001-\d{2})\b", spec))
    defined_ac = set(re.findall(r"(?m)^- \*\*(AC-I\d{2}):\*\*", spec))
    defined_tasks = set(re.findall(r"(?m)^\|\s*(T-\d{2})\s", tasks))
    issues.extend(exact_set_issue("spec engineering requirements", defined_req, EXPECTED_ENGINEERING_IDS))
    issues.extend(exact_set_issue("spec implementation acceptance criteria", defined_ac, EXPECTED_AC_IDS))
    issues.extend(exact_set_issue("task definitions", defined_tasks, EXPECTED_TASK_IDS))
    covered_ac, covered_tasks = set(), set()
    for row in rows:
        sid = row.get("source_id", "")
        ac = set(re.findall(r"\bAC-I\d{2}\b", row.get("implementation_acceptance_criteria", "")))
        task = set(re.findall(r"\bT-\d{2}\b", row.get("implementation_task", "")))
        req = set(re.findall(r"\bREQ-001-\d{2}\b", row.get("engineering_requirement_refs", "")))
        if not req <= defined_req:
            issues.append(f"traceability.csv references undefined engineering requirements for {sid}: {sorted(req-defined_req)}")
        if not ac <= defined_ac:
            issues.append(f"traceability.csv references undefined acceptance criteria for {sid}: {sorted(ac-defined_ac)}")
        if not task <= defined_tasks:
            issues.append(f"traceability.csv references undefined tasks for {sid}: {sorted(task-defined_tasks)}")
        covered_ac |= ac
        covered_tasks |= task
        for field in ("source_artifact", "evidence_artifact"):
            value = row.get(field, "").strip()
            for raw in re.split(r"[;,]", value):
                ref = raw.strip().strip("`")
                if not ref or ref.lower() in {"none", "n/a"}:
                    continue
                # References to the original supplied source set may be absent in a clean clone;
                # their checksums are reported separately as skipped.
                if ref.startswith("_reference/") and not (workspace / ref).exists():
                    continue
                if (field == "source_artifact"
                        and ref == UNAVAILABLE_HISTORICAL_SOURCE
                        and sid in UNAVAILABLE_HISTORICAL_SOURCE_IDS):
                    continue
                artifact = workspace / ref
                if not artifact.is_file() and (workspace / "GRP_AIENGINE" / ref).is_file():
                    artifact = workspace / "GRP_AIENGINE" / ref
                if not artifact.is_file():
                    pending = row.get("evidence_status", "").lower()
                    if field == "evidence_artifact" and any(word in pending for word in ("pending", "not run", "not executed")):
                        continue
                    issues.append(f"traceability.csv {field} for {sid} points to missing artifact: {ref}")
    issues.extend(exact_set_issue("acceptance criterion trace coverage", covered_ac, EXPECTED_AC_IDS))
    issues.extend(exact_set_issue("implementation task trace coverage", covered_tasks, EXPECTED_TASK_IDS))
    return issues


def verify_source_checksums(workspace: Path, register: Path) -> tuple[str, list[str]]:
    issues, missing = [], False
    try:
        lines = register.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError) as exc:
        return "FAILED", [f"cannot read source register: {exc}"]
    for line in lines:
        if not line.startswith("| `_reference/"):
            continue
        cells = [cell.strip().strip("`") for cell in line.strip().strip("|").split("|")]
        if len(cells) < 7:
            continue
        rel, byte_count, expected_hash = cells[0].replace("_reference/", "", 1), cells[4], cells[5]
        source = workspace / "_reference" / rel
        if not source.is_file():
            missing = True
            continue
        try:
            data = source.read_bytes()
            if len(data) != int(byte_count):
                issues.append(f"source byte count mismatch: _reference/{rel}")
            if hashlib.sha256(data).hexdigest() != expected_hash.lower():
                issues.append(f"source SHA-256 mismatch: _reference/{rel}")
        except (OSError, ValueError) as exc:
            issues.append(f"cannot verify source _reference/{rel}: {exc}")
    return ("FAILED" if issues else "SKIPPED" if missing else "PASSED"), issues


def verify_workspace(workspace: Path) -> list[str]:
    issues = []
    for name, required in REQUIRED_ROOT.items():
        repo = workspace / name
        if not repo.is_dir():
            issues.append(f"missing repository directory: {name}")
            continue
        for rel in required:
            if not (repo / rel).is_file():
                issues.append(f"missing required file: {name}/{rel}")
        if name == "GRP_AIENGINE":
            issues.extend(nonempty_file_issues(repo, required))
        issues.extend(f"{name}: {item}" for item in check_links(repo))

    ai = workspace / "GRP_AIENGINE"
    adr_dir = ai / "docs/adr"
    adrs = sorted(adr_dir.glob("ADR-[0-9][0-9][0-9].md")) if adr_dir.exists() else []
    expected_adrs = {f"ADR-{number:03d}.md" for number in range(1, 14)}
    actual_adrs = {path.name for path in adrs}
    issues.extend(exact_set_issue("canonical ADR files", actual_adrs, expected_adrs))
    for adr in adrs:
        try:
            content = adr.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            issues.append(f"cannot read ADR {adr.name}: {exc}")
            continue
        if "Project-owner approval" not in content or "validation: pending" not in content.lower():
            issues.append(f"ADR approval/pending status not explicit: {adr.name}")

    req_path = ai / "docs/requirements/requirements.csv"
    trace_path = ai / "docs/requirements/traceability.csv"
    uat_path = ai / "docs/requirements/uat-traceability.csv"
    issues.extend(validate_requirements_csv(req_path))
    issues.extend(validate_uat_csv(uat_path))
    issues.extend(validate_traceability_csv(trace_path))

    register = ai / "docs/requirements/source-register.md"
    print(f"Historical UAT source classification: {UNAVAILABLE_HISTORICAL_SOURCE} is retained as unverified provenance for UAT-01–UAT-25; no external path lookup is required.")
    if register.is_file():
        checksum_state, checksum_issues = verify_source_checksums(workspace, register)
        issues.extend(checksum_issues)
        print(f"Original source checksum verification: {checksum_state}" + (" (one or more originals unavailable)." if checksum_state == "SKIPPED" else "."))

    spec_path = ai / "docs/specs/GRP-001-repository-foundation/spec.md"
    tasks_path = ai / "docs/specs/GRP-001-repository-foundation/tasks.md"
    try:
        spec_text = spec_path.read_text(encoding="utf-8")
        ac_plan_ids = set(re.findall(r"\bAC-P\d{2}\b", spec_text))
        ac_impl_ids = set(re.findall(r"\bAC-I\d{2}\b", spec_text))
        issues.extend(exact_set_issue("planning acceptance criteria", ac_plan_ids, {f"AC-P{n:02d}" for n in range(1, 14)}))
        issues.extend(exact_set_issue("implementation acceptance criteria", ac_impl_ids, EXPECTED_AC_IDS))
    except (OSError, UnicodeError) as exc:
        issues.append(f"cannot read spec acceptance criteria: {exc}")
    issues.extend(task_identifier_issues(tasks_path))
    issues.extend(validate_trace_coverage(workspace, trace_path, spec_path, tasks_path))

    sync = ai / "scripts/sync_context.py"
    if sync.is_file():
        result = subprocess.run(
            [sys.executable, str(sync), "--workspace", str(workspace), "--check"],
            capture_output=True, text=True,
        )
        if result.returncode != 0:
            issues.append(f"shared-context check exited {result.returncode}: {(result.stderr or result.stdout).strip()}")
        elif result.stdout.strip():
            print(result.stdout.strip())
    return issues


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, help="workspace containing all three repositories")
    args = parser.parse_args(argv)
    try:
        workspace = (args.workspace or Path(__file__).resolve().parents[2]).resolve(strict=True)
        issues = verify_workspace(workspace)
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    if issues:
        for issue in issues:
            print(f"FAIL: {issue}", file=sys.stderr)
        return 1
    print("OK: required documentation, exact identifiers, traceability, ADR status, links and shared mirrors verified (read-only).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
