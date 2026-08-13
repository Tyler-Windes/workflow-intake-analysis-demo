"""Fail when intentionally public release versions do not match."""

from __future__ import annotations

import ast
import json
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SEMANTIC_VERSION = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+$")
CHANGELOG_HEADING = re.compile(r"^##\s+([0-9]+\.[0-9]+\.[0-9]+)\s*$", re.MULTILINE)


class VersionContractError(ValueError):
    """Raised when a release-bearing version is missing or inconsistent."""


def _pyproject_version(root: Path) -> str:
    document = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    project = document.get("project")
    if not isinstance(project, dict):
        raise VersionContractError("pyproject.toml is missing [project] metadata")
    version = project.get("version")
    if not isinstance(version, str):
        raise VersionContractError("pyproject.toml project.version must be a string")
    return version


def _package_version(root: Path) -> str:
    path = root / "src" / "workflow_intake" / "version.py"
    module = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    versions: list[str] = []
    for statement in module.body:
        if not isinstance(statement, ast.Assign):
            continue
        if not any(
            isinstance(target, ast.Name) and target.id == "__version__"
            for target in statement.targets
        ):
            continue
        if not isinstance(statement.value, ast.Constant) or not isinstance(
            statement.value.value, str
        ):
            raise VersionContractError(
                "workflow_intake.version.__version__ must be a string literal"
            )
        versions.append(statement.value.value)
    if len(versions) != 1:
        raise VersionContractError("workflow_intake.version must define __version__ exactly once")
    return versions[0]


def _application_version(root: Path) -> str:
    source = (root / "src" / "workflow_intake" / "api.py").read_text(encoding="utf-8")
    if not re.search(r"^from workflow_intake\.version import __version__$", source, re.MULTILINE):
        raise VersionContractError("FastAPI metadata must import the shared package version")
    if len(re.findall(r"^\s+version=__version__,$", source, re.MULTILINE)) != 1:
        raise VersionContractError(
            "FastAPI metadata must use the shared package version exactly once"
        )
    return _package_version(root)


def _openapi_version(root: Path) -> str:
    document = json.loads((root / "openapi" / "openapi.json").read_text(encoding="utf-8"))
    if not isinstance(document, dict):
        raise VersionContractError("openapi/openapi.json must contain an object")
    info = document.get("info")
    if not isinstance(info, dict):
        raise VersionContractError("openapi/openapi.json is missing info metadata")
    version = info.get("version")
    if not isinstance(version, str):
        raise VersionContractError("OpenAPI info.version must be a string")
    return version


def _newest_changelog_version(root: Path) -> str:
    text = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    match = CHANGELOG_HEADING.search(text)
    if match is None:
        raise VersionContractError("CHANGELOG.md has no semantic-version heading")
    return match.group(1)


def read_release_versions(root: Path = ROOT) -> dict[str, str]:
    """Read every intentionally public release version."""

    return {
        "pyproject.toml": _pyproject_version(root),
        "workflow_intake.version": _package_version(root),
        "FastAPI metadata": _application_version(root),
        "openapi/openapi.json": _openapi_version(root),
        "CHANGELOG.md newest entry": _newest_changelog_version(root),
    }


def validate_release_versions(root: Path = ROOT) -> dict[str, str]:
    """Return matching versions or raise with an exact mismatch report."""

    versions = read_release_versions(root)
    invalid = {
        name: value for name, value in versions.items() if not SEMANTIC_VERSION.fullmatch(value)
    }
    if invalid:
        raise VersionContractError(f"invalid semantic versions: {invalid}")
    if len(set(versions.values())) != 1:
        raise VersionContractError(f"release versions do not match: {versions}")
    return versions


def main() -> None:
    versions = validate_release_versions()
    print(json.dumps({"result": "PASS", "versions": versions}, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
