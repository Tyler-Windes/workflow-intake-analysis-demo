from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from workflow_intake.models import Finding, canonicalize_findings
from workflow_intake.pipeline import (
    DEFAULT_INPUT,
    _assert_validated_contract,
    run_pipeline,
    validate_workflow_item,
)


def raw_item() -> dict[str, object]:
    return {
        "item_id": "WF-901",
        "source": "email",
        "submitted_date": "2026-08-10",
        "request_type": "Access Issue",
        "description": "Synthetic record for canonical finding tests.",
        "reported_priority": "urgent",
        "assigned_team": "Support",
        "status": "in progress",
        "resolution_notes": None,
        "customer_impact": "Medium",
        "system_area": "reporting",
        "duplicate_of": None,
        "missing_info_flag": "false",
    }


def _finding(*, message: str, stage: str, finding_class: str = "domain") -> Finding:
    return Finding(
        rule_id="SYSTEM-CONTROL",
        severity="error",
        item_id="WF-901",
        source_locator="fixture:1",
        field="system_area",
        message=message,
        original_value="unknown",
        normalized_value="Needs Review",
        finding_class=finding_class,
        stage_provenance=(stage,),
        constraint_id="properties/system_area/enum" if finding_class == "schema" else "",
    )


def test_domain_finding_identity_excludes_message_and_merges_stage_events() -> None:
    normalization = _finding(message="Unrecognized system area", stage="normalization")
    validation = _finding(message="Value is outside the controlled set", stage="validation")

    findings = canonicalize_findings([normalization, validation])

    assert len(findings) == 1
    assert normalization.finding_id == validation.finding_id == findings[0].finding_id
    assert findings[0].message == "Unrecognized system area"
    assert findings[0].stage_provenance == ("normalization", "validation")
    assert findings[0].event_count == 2


def test_schema_constraint_and_stage_identity_remain_genuinely_distinct() -> None:
    first = _finding(message="enum failed", stage="schema:raw", finding_class="schema")
    other_constraint = Finding(
        **{
            **first.__dict__,
            "message": "type failed",
            "constraint_id": "properties/system_area/type",
        }
    )
    other_stage = Finding(
        **{
            **first.__dict__,
            "message": "cleaned enum failed",
            "stage_provenance": ("schema:cleaned",),
        }
    )

    findings = canonicalize_findings([first, other_constraint, other_stage])

    assert len(findings) == 3
    assert len({finding.finding_id for finding in findings}) == 3


def test_shared_core_collapses_repeated_domain_events_and_preserves_schema_event() -> None:
    item = raw_item()
    item["system_area"] = "not-controlled"
    item["missing_info_flag"] = "sometimes"

    result = validate_workflow_item(item, source_locator="fixture:canonical:1")
    findings = result["findings"]
    system_findings = [
        finding
        for finding in findings
        if finding["finding_class"] == "domain" and finding["rule_id"] == "SYSTEM-CONTROL"
    ]
    boolean_domain = [
        finding
        for finding in findings
        if finding["finding_class"] == "domain" and finding["rule_id"] == "BOOL-UNKNOWN"
    ]
    boolean_schema = [
        finding
        for finding in findings
        if finding["finding_class"] == "schema" and finding["field"] == "missing_info_flag"
    ]
    system_trace = [entry for entry in result["traceability"] if entry["field"] == "system_area"]

    assert len(system_findings) == 1
    assert system_findings[0]["stage_provenance"] == ["normalization", "validation"]
    assert system_findings[0]["event_count"] == 2
    assert len(boolean_domain) == 1
    assert boolean_domain[0]["stage_provenance"] == ["normalization", "validation"]
    assert len(boolean_schema) == 1
    assert result["record"]["validation_issue_count"] == len(result["findings"])
    assert len(result["record"]["validation_issues"]) == len(result["findings"])
    assert all(
        finding["finding_id"] in issue
        for finding, issue in zip(
            result["findings"], result["record"]["validation_issues"], strict=True
        )
    )
    assert system_trace[0]["finding_ids"] == [system_findings[0]["finding_id"]]
    assert system_trace[0]["finding_event_provenance"] == [
        f"{system_findings[0]['finding_id']}@normalization",
        f"{system_findings[0]['finding_id']}@validation",
    ]


def test_validated_summary_count_must_equal_issue_entries() -> None:
    with pytest.raises(RuntimeError, match="finding summary is inconsistent"):
        _assert_validated_contract(
            [{"validation_issue_count": 1, "validation_issues": []}],
            ["fixture:summary:1"],
        )


def _copy_input(project_root: Path, source: Path = DEFAULT_INPUT) -> Path:
    destination = project_root / "data" / "raw" / "workflow_intake_sample.csv"
    destination.parent.mkdir(parents=True)
    shutil.copyfile(source, destination)
    return destination


def test_repository_relative_paths_are_resolved_and_reported_without_late_failure(
    tmp_path: Path, monkeypatch: object
) -> None:
    from workflow_intake import pipeline

    project_root = tmp_path / "project"
    _copy_input(project_root)
    monkeypatch.setattr(pipeline, "ROOT", project_root)

    result = run_pipeline(
        Path("data/raw/workflow_intake_sample.csv"),
        Path("data/processed"),
    )

    assert result["source_path"] == "data/raw/workflow_intake_sample.csv"
    assert result["output_dir"] == "data/processed"
    assert all(not Path(output["path"]).is_absolute() for output in result["outputs"].values())
    assert (project_root / "data" / "processed" / "validation_findings.csv").is_file()


def test_absolute_external_paths_remain_safe_absolute_paths(
    tmp_path: Path, monkeypatch: object
) -> None:
    from workflow_intake import pipeline

    project_root = tmp_path / "project"
    project_root.mkdir()
    external_input = tmp_path / "external-input.csv"
    shutil.copyfile(DEFAULT_INPUT, external_input)
    external_output = tmp_path / "external-output"
    monkeypatch.setattr(pipeline, "ROOT", project_root)

    result = run_pipeline(external_input.resolve(), external_output.resolve())

    assert result["source_path"] == str(external_input.resolve())
    assert result["output_dir"] == str(external_output.resolve())
    assert all(Path(output["path"]).is_absolute() for output in result["outputs"].values())
