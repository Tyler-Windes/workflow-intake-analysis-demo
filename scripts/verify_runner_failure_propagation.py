"""Prove the PowerShell and CMD wrappers stop after an early native failure."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


def _powershell_executable() -> str:
    executable = shutil.which("pwsh") or shutil.which("powershell")
    if executable is None:
        raise RuntimeError("PowerShell 5.1 or PowerShell 7 is required")
    return executable


def _run_wrapper(
    command: list[str],
    site_directory: Path,
    marker: Path,
    *,
    expected_exit_code: int,
    shadow_errorlevel: bool,
) -> dict[str, Any]:
    marker.unlink(missing_ok=True)
    environment = os.environ.copy()
    environment["WORKFLOW_INTAKE_PYTHON"] = sys.executable
    environment["PYTHONPATH"] = str(site_directory)
    if shadow_errorlevel:
        environment["ERRORLEVEL"] = "0"
    else:
        environment.pop("ERRORLEVEL", None)
    completed = subprocess.run(
        command,
        cwd=ROOT,
        env=environment,
        check=False,
        capture_output=True,
        text=True,
    )
    calls = marker.read_text(encoding="utf-8").splitlines() if marker.exists() else []
    unsigned_exit_code = expected_exit_code % (2**32)
    native_failure_observed = (
        completed.returncode
        in {
            expected_exit_code,
            unsigned_exit_code,
        }
        or f"exit code {expected_exit_code}" in completed.stderr
    )
    return {
        "command": command,
        "exit_code": completed.returncode,
        "stub_invocation_count": len(calls),
        "stdout": completed.stdout,
        "stderr": completed.stderr,
        "native_failure_observed": native_failure_observed,
        "passed": completed.returncode != 0 and len(calls) == 1 and native_failure_observed,
    }


def _verify_exit_code(
    temporary_path: Path, *, exit_code: int, shadow_errorlevel: bool = False
) -> dict[str, Any]:
    suffix = f"{exit_code}-shadow" if shadow_errorlevel else str(exit_code)
    case_directory = temporary_path / f"case-{suffix}"
    case_directory.mkdir()
    marker = case_directory / "invocations.txt"
    sitecustomize = case_directory / "sitecustomize.py"
    sitecustomize.write_text(
        "from pathlib import Path\n"
        "import os\n"
        "import sys\n"
        f"with Path({str(marker)!r}).open('a', encoding='utf-8') as marker:\n"
        "    marker.write('invoked\\n')\n"
        f"sys.stderr.write('Intentional runner verification failure exit code {exit_code}\\n')\n"
        "sys.stderr.flush()\n"
        f"os._exit({exit_code})\n",
        encoding="utf-8",
        newline="\n",
    )

    powershell = _run_wrapper(
        [
            _powershell_executable(),
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(ROOT / "scripts" / "run_all.ps1"),
        ],
        case_directory,
        marker,
        expected_exit_code=exit_code,
        shadow_errorlevel=shadow_errorlevel,
    )
    command_prompt = _run_wrapper(
        ["cmd.exe", "/d", "/c", str(ROOT / "scripts" / "run_all.cmd")],
        case_directory,
        marker,
        expected_exit_code=exit_code,
        shadow_errorlevel=shadow_errorlevel,
    )
    return {
        "expected_early_exit_code": exit_code,
        "shadow_errorlevel": shadow_errorlevel,
        "powershell": powershell,
        "command_prompt": command_prompt,
        "passed": powershell["passed"] and command_prompt["passed"],
    }


def verify_runner_failure_propagation() -> dict[str, Any]:
    if os.name != "nt":
        raise RuntimeError("PowerShell/CMD runner verification requires Windows")

    with tempfile.TemporaryDirectory(prefix="workflow-intake-runner-negative-") as temporary:
        temporary_path = Path(temporary)
        cases = {
            "positive_23": _verify_exit_code(temporary_path, exit_code=23),
            "negative_1": _verify_exit_code(temporary_path, exit_code=-1),
            "shadowed_positive_23": _verify_exit_code(
                temporary_path,
                exit_code=23,
                shadow_errorlevel=True,
            ),
        }

    result = {
        "result": "PASS" if all(case["passed"] for case in cases.values()) else "FAIL",
        "cases": cases,
    }
    return result


def main() -> None:
    result = verify_runner_failure_propagation()
    print(json.dumps(result, indent=2, sort_keys=True))
    raise SystemExit(0 if result["result"] == "PASS" else 1)


if __name__ == "__main__":
    main()
