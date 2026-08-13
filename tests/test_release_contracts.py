from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from scripts.check_ci_trigger_contract import (
    WorkflowContractError,
    validate_workflow_contract,
)
from scripts.check_release_version import VersionContractError, validate_release_versions

ROOT = Path(__file__).resolve().parents[1]


def test_release_versions_match_the_first_stable_release() -> None:
    versions = validate_release_versions(ROOT)

    assert set(versions.values()) == {"1.0.0"}


def test_release_version_gate_fails_on_generated_contract_drift(tmp_path: Path) -> None:
    paths = (
        Path("pyproject.toml"),
        Path("CHANGELOG.md"),
        Path("src/workflow_intake/version.py"),
        Path("src/workflow_intake/api.py"),
        Path("openapi/openapi.json"),
    )
    for relative in paths:
        destination = tmp_path / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / relative, destination)

    openapi_path = tmp_path / "openapi/openapi.json"
    openapi = json.loads(openapi_path.read_text(encoding="utf-8"))
    openapi["info"]["version"] = "9.9.9"
    openapi_path.write_text(json.dumps(openapi), encoding="utf-8")

    with pytest.raises(VersionContractError, match="release versions do not match"):
        validate_release_versions(tmp_path)


def test_ci_trigger_contract_covers_main_release_pull_requests_and_dispatch() -> None:
    contract = validate_workflow_contract(ROOT)

    assert contract["events"] == ("push", "pull_request", "workflow_dispatch")
    assert contract["push_branches"] == ("main", "release/**")
    assert contract["actions_pinned"] is True


def test_ci_trigger_gate_fails_when_main_push_validation_is_removed(tmp_path: Path) -> None:
    workflow = tmp_path / ".github/workflows/ci.yml"
    workflow.parent.mkdir(parents=True)
    source = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    workflow.write_text(source.replace("      - main\n", "", 1), encoding="utf-8")

    with pytest.raises(WorkflowContractError, match="push branches must be"):
        validate_workflow_contract(tmp_path)
