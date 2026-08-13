"""Verify the workflow events and immutable Action references used by CI."""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = Path(".github/workflows/ci.yml")
EXPECTED_EVENTS = ("push", "pull_request", "workflow_dispatch")
EXPECTED_PUSH_BRANCHES = ("main", "release/**")
PINNED_ACTION = re.compile(r"^[^@\s]+@[0-9a-f]{40}$")


class WorkflowContractError(ValueError):
    """Raised when the workflow trigger or Action pin contract changes."""


def _indented_block(lines: list[str], key: str, indent: int) -> list[str]:
    marker = f"{' ' * indent}{key}:"
    starts = [index for index, line in enumerate(lines) if line.rstrip() == marker]
    if len(starts) != 1:
        raise WorkflowContractError(f"expected one {key!r} key at indentation {indent}")
    block: list[str] = []
    for line in lines[starts[0] + 1 :]:
        if line.strip() and len(line) - len(line.lstrip(" ")) <= indent:
            break
        block.append(line)
    return block


def _direct_mapping_keys(lines: list[str], indent: int) -> tuple[str, ...]:
    pattern = re.compile(r"^" + (" " * indent) + r"([A-Za-z_][A-Za-z0-9_-]*):(?:\s.*)?$")
    keys: list[str] = []
    for line in lines:
        match = pattern.match(line)
        if match is not None:
            keys.append(match.group(1))
    return tuple(keys)


def _sequence_values(lines: list[str], indent: int) -> tuple[str, ...]:
    pattern = re.compile(r"^" + (" " * indent) + r"-\s+(.+?)\s*$")
    values: list[str] = []
    for line in lines:
        match = pattern.match(line)
        if match is None:
            continue
        value = match.group(1)
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
            value = value[1:-1]
        values.append(value)
    return tuple(values)


def read_workflow_contract(root: Path = ROOT) -> dict[str, object]:
    """Read the bounded workflow contract without a YAML runtime dependency."""

    text = (root / WORKFLOW).read_text(encoding="utf-8")
    lines = text.splitlines()
    on_block = _indented_block(lines, "on", 0)
    events = _direct_mapping_keys(on_block, 2)
    push_block = _indented_block(on_block, "push", 2)
    branches_block = _indented_block(push_block, "branches", 4)
    push_branches = _sequence_values(branches_block, 6)
    action_uses = tuple(re.findall(r"^\s*uses:\s*([^\s]+)\s*$", text, re.MULTILINE))
    return {
        "events": events,
        "push_branches": push_branches,
        "action_uses": action_uses,
        "actions_pinned": bool(action_uses)
        and all(PINNED_ACTION.fullmatch(value) for value in action_uses),
    }


def validate_workflow_contract(root: Path = ROOT) -> dict[str, object]:
    """Return the workflow contract or raise on trigger or pin drift."""

    contract = read_workflow_contract(root)
    if contract["events"] != EXPECTED_EVENTS:
        raise WorkflowContractError(
            f"workflow events must be {EXPECTED_EVENTS}, found {contract['events']}"
        )
    if contract["push_branches"] != EXPECTED_PUSH_BRANCHES:
        raise WorkflowContractError(
            f"push branches must be {EXPECTED_PUSH_BRANCHES}, found {contract['push_branches']}"
        )
    if not contract["actions_pinned"]:
        raise WorkflowContractError(
            "every Action reference must use a full 40-character commit SHA"
        )
    return contract


def main() -> None:
    contract = validate_workflow_contract()
    print(json.dumps({"result": "PASS", **contract}, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
