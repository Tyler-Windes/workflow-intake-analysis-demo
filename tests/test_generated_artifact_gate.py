from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from scripts.check_generated_artifacts import run_generated_artifact_gate

ARTIFACT = Path("data/processed/generated.txt")
SCAN_ROOT = Path("data/processed")


def _git(root: Path, *arguments: str) -> None:
    subprocess.run(["git", "-C", str(root), *arguments], check=True, capture_output=True)


def _repository(tmp_path: Path, committed_value: str) -> tuple[Path, Path]:
    root = tmp_path / "repository"
    artifact = root / ARTIFACT
    artifact.parent.mkdir(parents=True)
    artifact.write_text(committed_value, encoding="utf-8", newline="\n")
    _git(root, "init", "--quiet")
    _git(root, "add", ARTIFACT.as_posix())
    _git(
        root,
        "-c",
        "user.name=Workflow Intake Test",
        "-c",
        "user.email=workflow-intake-test@invalid.example",
        "commit",
        "--quiet",
        "-m",
        "test fixture",
    )
    return root, artifact


def _command(source: str) -> list[list[str]]:
    return [[sys.executable, "-c", source]]


def _run(root: Path, command: str) -> dict[str, object]:
    return run_generated_artifact_gate(
        project_root=root,
        expected_paths={ARTIFACT},
        scan_roots={SCAN_ROOT},
        allowed_static_files=set(),
        protected_paths=set(),
        generation_commands=_command(command),
    )


def test_gate_passes_when_fresh_generation_matches_committed_bytes(tmp_path: Path) -> None:
    root, artifact = _repository(tmp_path, "fresh\n")
    command = (
        "from pathlib import Path; "
        f"Path({str(artifact)!r}).write_text('fresh\\n', encoding='utf-8', newline='\\n')"
    )

    result = _run(root, command)

    assert result["result"] == "PASS"
    assert result["drift_paths"] == []


def test_gate_fails_when_committed_generated_file_is_stale(tmp_path: Path) -> None:
    root, artifact = _repository(tmp_path, "stale\n")
    command = (
        "from pathlib import Path; "
        f"Path({str(artifact)!r}).write_text('fresh\\n', encoding='utf-8', newline='\\n')"
    )

    result = _run(root, command)

    assert result["result"] == "FAIL"
    assert result["reason"] == "GENERATED_DRIFT"
    assert ARTIFACT.as_posix() in result["drift_paths"]


def test_gate_fails_on_deleted_expected_artifact(tmp_path: Path) -> None:
    root, artifact = _repository(tmp_path, "fresh\n")
    command = f"from pathlib import Path; Path({str(artifact)!r}).unlink()"

    result = _run(root, command)

    assert result["result"] == "FAIL"
    assert ARTIFACT.as_posix() in result["missing_expected_artifacts"]


def test_gate_fails_on_unexpected_untracked_generated_artifact(tmp_path: Path) -> None:
    root, artifact = _repository(tmp_path, "fresh\n")
    unexpected = artifact.parent / "unexpected.txt"
    command = (
        "from pathlib import Path; "
        f"Path({str(unexpected)!r}).write_text('unexpected\\n', encoding='utf-8')"
    )

    result = _run(root, command)

    assert result["result"] == "FAIL"
    assert "data/processed/unexpected.txt" in result["unexpected_generated_artifacts"]


def test_gate_fails_when_representative_snapshot_is_stale(tmp_path: Path) -> None:
    root, artifact = _repository(tmp_path, "fresh\n")
    snapshot = root / "data" / "examples" / "generated.txt"
    snapshot.parent.mkdir(parents=True)
    snapshot.write_text("stale\n", encoding="utf-8", newline="\n")
    _git(root, "add", snapshot.relative_to(root).as_posix())
    _git(
        root,
        "-c",
        "user.name=Workflow Intake Test",
        "-c",
        "user.email=workflow-intake-test@invalid.example",
        "commit",
        "--quiet",
        "-m",
        "add representative snapshot",
    )
    command = (
        "from pathlib import Path; "
        f"Path({str(artifact)!r}).write_text('fresh\\n', encoding='utf-8', newline='\\n')"
    )

    result = run_generated_artifact_gate(
        project_root=root,
        expected_paths={ARTIFACT},
        scan_roots={SCAN_ROOT},
        allowed_static_files=set(),
        protected_paths=set(),
        generation_commands=_command(command),
        committed_generated_paths={ARTIFACT},
        representative_artifacts={ARTIFACT: snapshot.relative_to(root)},
    )

    assert result["result"] == "FAIL"
    assert result["representative_artifact_mismatches"] == ["data/examples/generated.txt"]


def test_gate_refuses_any_preexisting_dirty_path_before_generation(tmp_path: Path) -> None:
    root, artifact = _repository(tmp_path, "fresh\n")
    unrelated = root / "notes.txt"
    unrelated.write_text("preexisting untracked state\n", encoding="utf-8")
    marker = root / "generator-ran.txt"
    command = (
        f"from pathlib import Path; Path({str(marker)!r}).write_text('ran\\n', encoding='utf-8')"
    )

    result = _run(root, command)

    assert result["result"] == "FAIL"
    assert result["reason"] == "PRE_GENERATION_WORKTREE_NOT_CLEAN"
    assert "notes.txt" in result["drift_paths"]
    assert not marker.exists()


def test_gate_reports_full_drift_when_generator_fails_outside_controlled_scope(
    tmp_path: Path,
) -> None:
    root, _artifact = _repository(tmp_path, "fresh\n")
    residue = root / "failure-residue.txt"
    command = (
        "from pathlib import Path; import sys; "
        f"Path({str(residue)!r}).write_text('residue\\n', encoding='utf-8'); "
        "sys.exit(7)"
    )

    result = _run(root, command)

    assert result["result"] == "FAIL"
    assert result["reason"] == "GENERATION_COMMAND_FAILED"
    assert "failure-residue.txt" in result["drift_paths"]


def test_gate_requires_its_own_committed_history(tmp_path: Path) -> None:
    root = tmp_path / "export"
    root.mkdir()
    for scenario in ("archive", "empty repository", "nested export"):
        if scenario == "empty repository":
            _git(root, "init", "--quiet")
        if scenario == "nested export":
            parent, _ = _repository(tmp_path, "committed\n")
            root = parent / "nested"
            root.mkdir()
        report = _run(root, "raise AssertionError('do not regenerate')")
        assert report["reason"] == "GIT_BASELINE_REQUIRED"
        assert report["result"] == "FAIL"
