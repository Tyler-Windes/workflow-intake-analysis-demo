"""Regenerate every committed truth artifact and fail closed on repository drift."""

from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.dont_write_bytecode = True
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from workflow_intake.reporting import REPORT_PATHS  # noqa: E402
from workflow_intake.sqlite_store import QUERY_FILES, _named_queries  # noqa: E402

PIPELINE_OUTPUTS = {
    Path("data/processed/workflow_items_clean.csv"),
    Path("data/processed/workflow_items_validated.csv"),
    Path("data/processed/validation_findings.csv"),
    Path("data/processed/transformation_traceability.csv"),
    Path("data/processed/transformation_traceability.json"),
}
COMMITTED_GENERATED_PATHS = {Path("openapi/openapi.json")}
REPRESENTATIVE_ARTIFACTS = {
    Path("data/processed/workflow_items_clean.csv"): Path("data/examples/workflow_items_clean.csv"),
    Path("data/processed/workflow_items_validated.csv"): Path(
        "data/examples/workflow_items_validated.csv"
    ),
    Path("data/processed/validation_findings.csv"): Path("data/examples/validation_findings.csv"),
    Path("data/processed/transformation_traceability.csv"): Path(
        "data/examples/transformation_traceability.csv"
    ),
    Path("reports/generated/stakeholder_summary.md"): Path("reports/sample_summary.md"),
    Path("reports/generated/sql/summary_metrics.csv"): Path(
        "reports/examples/sql/summary_metrics.csv"
    ),
    Path("reports/generated/sql/review_required_records.csv"): Path(
        "reports/examples/sql/review_required_records.csv"
    ),
}
PROTECTED_POINTERS: set[Path] = set()
SCAN_ROOTS = {
    Path("data/processed"),
    Path("reports/generated"),
    Path("openapi"),
}
ALLOWED_STATIC_FILES = {Path("data/processed/README.md")}


@dataclass(frozen=True)
class WorktreeState:
    unstaged_tracked: tuple[str, ...]
    staged_tracked: tuple[str, ...]
    untracked: tuple[str, ...]

    @property
    def paths(self) -> tuple[str, ...]:
        return tuple(
            sorted(set(self.unstaged_tracked) | set(self.staged_tracked) | set(self.untracked))
        )


def _git_output(root: Path, arguments: list[str], pathspecs: tuple[str, ...] = ()) -> bytes:
    command = ["git", "-C", str(root), *arguments]
    if pathspecs:
        command.extend(["--", *pathspecs])
    completed = subprocess.run(command, check=False, capture_output=True)
    if completed.returncode != 0:
        detail = completed.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"Git command failed ({completed.returncode}): {detail}")
    return completed.stdout


def _nul_paths(value: bytes) -> tuple[str, ...]:
    return tuple(
        sorted(
            item.decode("utf-8", errors="surrogateescape").replace("\\", "/")
            for item in value.split(b"\0")
            if item
        )
    )


def _worktree_state(root: Path, pathspecs: tuple[str, ...] = ()) -> WorktreeState:
    return WorktreeState(
        unstaged_tracked=_nul_paths(
            _git_output(root, ["diff", "--name-only", "--no-renames", "-z"], pathspecs)
        ),
        staged_tracked=_nul_paths(
            _git_output(
                root,
                ["diff", "--cached", "--name-only", "--no-renames", "-z"],
                pathspecs,
            )
        ),
        untracked=_nul_paths(
            _git_output(root, ["ls-files", "--others", "--exclude-standard", "-z"], pathspecs)
        ),
    )


def _expected_paths() -> set[Path]:
    sql_outputs = {
        Path("reports/generated/sql") / f"{name}.csv"
        for query_file in QUERY_FILES
        for name, _query in _named_queries(query_file)
    }
    generated_reports = {path.relative_to(ROOT) for path in REPORT_PATHS.values()}
    return PIPELINE_OUTPUTS | sql_outputs | generated_reports | {Path("openapi/openapi.json")}


def _files_under(root: Path, directories: set[Path]) -> set[Path]:
    files: set[Path] = set()
    for relative_directory in directories:
        directory = root / relative_directory
        if not directory.exists():
            continue
        files.update(path.relative_to(root) for path in directory.rglob("*") if path.is_file())
    return files


def _tracked_paths(root: Path, paths: set[Path]) -> set[Path]:
    if not paths:
        return set()
    pathspecs = tuple(sorted(path.as_posix() for path in paths))
    return {Path(path) for path in _nul_paths(_git_output(root, ["ls-files", "-z"], pathspecs))}


def _default_generation_commands() -> list[list[str]]:
    return [
        [sys.executable, "-m", "workflow_intake.pipeline"],
        [sys.executable, "scripts/build_database.py"],
        [sys.executable, "scripts/generate_reports.py"],
        [sys.executable, "scripts/generate_openapi.py"],
    ]


def run_generated_artifact_gate(
    *,
    project_root: Path = ROOT,
    expected_paths: set[Path] | None = None,
    scan_roots: set[Path] | None = None,
    allowed_static_files: set[Path] | None = None,
    protected_paths: set[Path] | None = None,
    generation_commands: list[list[str]] | None = None,
    committed_generated_paths: set[Path] | None = None,
    representative_artifacts: Mapping[Path, Path] | None = None,
) -> dict[str, Any]:
    """Run generation and prove its committed artifacts exactly match Git HEAD."""

    root = project_root.resolve()
    # Exports can sit inside an unrelated repository. Check the actual root.
    try:
        top = _git_output(root, ["rev-parse", "--show-toplevel"]).decode().strip()
        _git_output(root, ["rev-parse", "--verify", "HEAD^{commit}"])
        ready = Path(top).resolve() == root
    except (OSError, RuntimeError):
        ready = False
    if not ready:
        return {
            "result": "FAIL",
            "reason": "GIT_BASELINE_REQUIRED",
            "action": "Run this check at the root of a clean Git checkout with a commit.",
            "drift_paths": [],
        }
    expected = expected_paths if expected_paths is not None else _expected_paths()
    scans = scan_roots if scan_roots is not None else SCAN_ROOTS
    allowed_static = (
        allowed_static_files if allowed_static_files is not None else ALLOWED_STATIC_FILES
    )
    protected = protected_paths if protected_paths is not None else PROTECTED_POINTERS
    committed_generated = (
        expected if committed_generated_paths is None else committed_generated_paths
    )
    representatives = dict(representative_artifacts or {})
    commands = (
        generation_commands if generation_commands is not None else _default_generation_commands()
    )
    representative_destinations = set(representatives.values())
    controlled_pathspecs = tuple(
        sorted(
            {path.as_posix() for path in scans}
            | {path.as_posix() for path in protected}
            | {path.as_posix() for path in representative_destinations}
        )
    )

    pre_full = _worktree_state(root)
    if pre_full.paths:
        return {
            "result": "FAIL",
            "reason": "PRE_GENERATION_WORKTREE_NOT_CLEAN",
            "pre_generation_state": asdict(pre_full),
            "drift_paths": list(pre_full.paths),
        }

    command_records: list[dict[str, Any]] = []
    for command in commands:
        completed = subprocess.run(command, cwd=root, check=False)
        command_records.append(
            {
                "command": command,
                "exit_code": completed.returncode,
            }
        )
        if completed.returncode != 0:
            return {
                "result": "FAIL",
                "reason": "GENERATION_COMMAND_FAILED",
                "pre_generation_state": asdict(pre_full),
                "commands": command_records,
                "drift_paths": list(_worktree_state(root).paths),
            }

    actual_generated = _files_under(root, scans) - allowed_static
    missing = sorted(path.as_posix() for path in expected if not (root / path).is_file())
    unexpected = sorted(path.as_posix() for path in actual_generated - expected)
    missing_representatives = sorted(
        path.as_posix() for path in representative_destinations if not (root / path).is_file()
    )
    representative_mismatches = sorted(
        destination.as_posix()
        for generated, destination in representatives.items()
        if (root / generated).is_file()
        and (root / destination).is_file()
        and (root / generated).read_bytes() != (root / destination).read_bytes()
    )
    required_tracked = committed_generated | protected | representative_destinations
    tracked = _tracked_paths(root, required_tracked)
    untracked_required = sorted(path.as_posix() for path in required_tracked - tracked)
    post_controlled = _worktree_state(root, controlled_pathspecs)
    post_full = _worktree_state(root)
    pre_full_paths = set(pre_full.paths)
    unexpected_repository_drift = sorted(set(post_full.paths) - pre_full_paths)
    drift_paths = sorted(
        set(post_controlled.paths)
        | set(missing)
        | set(unexpected)
        | set(missing_representatives)
        | set(representative_mismatches)
        | set(untracked_required)
        | set(unexpected_repository_drift)
    )

    return {
        "result": "PASS" if not drift_paths else "FAIL",
        "reason": "GENERATED_ARTIFACTS_MATCH_HEAD" if not drift_paths else "GENERATED_DRIFT",
        "pre_generation_state": asdict(pre_full),
        "post_generation_state": asdict(post_full),
        "commands": command_records,
        "expected_generated_file_count": len(expected),
        "committed_generated_file_count": len(committed_generated),
        "representative_artifact_count": len(representatives),
        "protected_pointer_count": len(protected),
        "missing_expected_artifacts": missing,
        "missing_representative_artifacts": missing_representatives,
        "representative_artifact_mismatches": representative_mismatches,
        "unexpected_generated_artifacts": unexpected,
        "untracked_required_artifacts": untracked_required,
        "unexpected_repository_drift": unexpected_repository_drift,
        "drift_paths": drift_paths,
    }


def main() -> None:
    result = run_generated_artifact_gate(
        committed_generated_paths=COMMITTED_GENERATED_PATHS,
        representative_artifacts=REPRESENTATIVE_ARTIFACTS,
    )
    if result["reason"] == "GIT_BASELINE_REQUIRED":
        raise SystemExit(result["action"])
    print(json.dumps(result, indent=2, sort_keys=True))
    raise SystemExit(0 if result["result"] == "PASS" else 1)


if __name__ == "__main__":
    main()
