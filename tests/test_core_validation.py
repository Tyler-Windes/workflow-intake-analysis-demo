from __future__ import annotations

import csv
import hashlib
import json
from copy import deepcopy
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

from workflow_intake import validate_workflow_batch, validate_workflow_item
from workflow_intake.models import Finding, ValidationResult
from workflow_intake.normalization import (
    normalize_bool,
    normalize_priority,
    normalize_status,
    normalize_system_area,
)
from workflow_intake.pipeline import DEFAULT_INPUT, run_pipeline

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_DIR = ROOT / "schemas"


def raw_item(item_id: str = "WF-901") -> dict[str, object]:
    return {
        "item_id": item_id,
        "source": "email",
        "submitted_date": "2026-08-10",
        "request_type": "Access Issue",
        "description": "Synthetic access issue for deterministic testing.",
        "reported_priority": "urgent",
        "assigned_team": "Support",
        "status": "in progress",
        "resolution_notes": None,
        "customer_impact": "Medium",
        "system_area": "reporting",
        "duplicate_of": None,
        "missing_info_flag": "false",
    }


@pytest.mark.parametrize(
    ("value", "expected"),
    [("urgent", "High"), ("P2", "Medium"), ("p3", "Low"), ("unknown", "Needs Review")],
)
def test_priority_normalization(value: str, expected: str) -> None:
    assert normalize_priority(value) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("open", "Open"),
        ("in-progress", "In Progress"),
        ("closed", "Closed"),
        ("hold", "Needs Review"),
    ],
)
def test_status_normalization(value: str, expected: str) -> None:
    assert normalize_status(value) == expected


def test_system_area_and_boolean_normalization() -> None:
    assert normalize_system_area("data quality") == "Data Quality"
    assert normalize_system_area("unmapped") == "Needs Review"
    assert normalize_bool("TRUE") is True
    assert normalize_bool("no") is False
    assert normalize_bool("sometimes") is None
    assert normalize_bool(None) is None


def test_unknown_boolean_remains_unknown_and_requires_review() -> None:
    item = raw_item()
    item["missing_info_flag"] = "sometimes"

    result = validate_workflow_item(item)

    assert result["valid"] is False
    assert result["record"]["missing_info_flag"] is None
    assert result["record"]["human_review_status"] == "Required"
    assert any(finding["rule_id"].startswith("BOOL-") for finding in result["findings"])


def test_validation_result_response_helpers_preserve_state() -> None:
    valid = ValidationResult(records=[{"item_id": "WF-901"}], findings=[], traceability=[])
    assert valid.valid is True
    assert valid.single_response() == {
        "valid": True,
        "record": {"item_id": "WF-901"},
        "findings": [],
        "traceability": [],
    }
    assert valid.batch_response()["records"] == [{"item_id": "WF-901"}]

    finding = Finding(
        rule_id="REQ-FIELD",
        severity="error",
        item_id="WF-901",
        source_locator="test:1",
        field="description",
        message="Description is required.",
    )
    invalid = ValidationResult(
        records=[{"item_id": "WF-901"}, {"item_id": "WF-902"}],
        findings=[finding],
        traceability=[],
    )
    assert invalid.valid is False
    assert invalid.batch_response()["findings"][0]["finding_id"] == finding.finding_id
    with pytest.raises(ValueError, match="exactly one record"):
        invalid.single_response()


def test_required_date_ownership_and_closure_rules() -> None:
    missing = raw_item("WF-902")
    del missing["description"]
    invalid_date = raw_item("WF-903")
    invalid_date["submitted_date"] = "2026-02-30"
    owner = raw_item("WF-904")
    owner["assigned_team"] = None
    closed = raw_item("WF-905")
    closed["status"] = "closed"
    closed["resolution_notes"] = None

    result = validate_workflow_batch([missing, invalid_date, owner, closed])
    rule_ids = {finding["rule_id"] for finding in result["findings"]}

    assert {"SCHEMA-RAW", "REQ-FIELD", "DATE-FORMAT"} <= rule_ids
    assert "OWNERSHIP-REQUIRED" in rule_ids
    assert "CLOSURE-NOTES-REQUIRED" in rule_ids


def test_duplicate_rules_are_unique_referential_and_order_independent() -> None:
    target = raw_item("WF-910")
    duplicate = raw_item("WF-911")
    duplicate["duplicate_of"] = "WF-910"
    assert validate_workflow_batch([duplicate, target])["valid"] is True
    assert validate_workflow_batch([target, duplicate])["valid"] is True

    missing = deepcopy(duplicate)
    missing["duplicate_of"] = "WF-999"
    assert any(
        finding["rule_id"] == "REF-TARGET-MISSING"
        for finding in validate_workflow_batch([missing, target])["findings"]
    )

    self_reference = raw_item("WF-912")
    self_reference["duplicate_of"] = "WF-912"
    assert any(
        finding["rule_id"] == "REF-SELF"
        for finding in validate_workflow_batch([self_reference])["findings"]
    )

    repeated = raw_item("WF-913")
    assert any(
        finding["rule_id"] == "BATCH-ID-DUPLICATE"
        for finding in validate_workflow_batch([repeated, deepcopy(repeated)])["findings"]
    )


def _schema(name: str) -> dict[str, object]:
    return json.loads((SCHEMA_DIR / name).read_text(encoding="utf-8"))


def _registry() -> Registry:
    registry = Registry()
    for path in SCHEMA_DIR.glob("*.schema.json"):
        schema = json.loads(path.read_text(encoding="utf-8"))
        if "$id" in schema:
            registry = registry.with_resource(schema["$id"], Resource.from_contents(schema))
    return registry


def test_stage_schemas_are_real_draft_202012_and_closed() -> None:
    for path in SCHEMA_DIR.glob("*.schema.json"):
        schema = json.loads(path.read_text(encoding="utf-8"))
        assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
        Draft202012Validator.check_schema(schema)

    request_schema = _schema("api_validation_request.schema.json")
    validator = Draft202012Validator(
        request_schema, registry=_registry(), format_checker=FormatChecker()
    )
    validator.validate(raw_item())
    uppercase_boolean = raw_item("WF-914")
    uppercase_boolean["missing_info_flag"] = "TRUE"
    validator.validate(uppercase_boolean)
    reviewable_transport = raw_item("BAD-ID")
    reviewable_transport["source"] = "fax"
    reviewable_transport["submitted_date"] = "not-a-date"
    reviewable_transport["missing_info_flag"] = 2
    validator.validate(reviewable_transport)
    extra = raw_item("WF-915")
    extra["unexpected"] = "blocked"
    assert list(validator.iter_errors(extra))


def _hashes(directory: Path) -> dict[str, str]:
    return {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(directory.glob("*"))
        if path.is_file()
    }


def test_pipeline_is_deterministic_and_preserves_raw_source(tmp_path: Path) -> None:
    raw_hash = hashlib.sha256(DEFAULT_INPUT.read_bytes()).hexdigest()
    first = run_pipeline(DEFAULT_INPUT, tmp_path)
    first_hashes = _hashes(tmp_path)
    second = run_pipeline(DEFAULT_INPUT, tmp_path)

    assert first == second
    assert first_hashes == _hashes(tmp_path)
    assert first["record_count"] == 30
    assert first["valid_record_count"] == 21
    assert first["invalid_record_count"] == 9
    assert hashlib.sha256(DEFAULT_INPUT.read_bytes()).hexdigest() == raw_hash

    with (tmp_path / "transformation_traceability.csv").open(
        "r", newline="", encoding="utf-8"
    ) as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 420
    assert {row["item_id"] for row in rows} == {f"WF-{index:03d}" for index in range(1, 31)}
    assert all(row["source_locator"] and row["output_record_identity"] for row in rows)


def test_edge_cases_are_separate_from_preserved_raw_sample() -> None:
    fixture = ROOT / "tests" / "fixtures" / "workflow_edge_cases.csv"
    with fixture.open("r", newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    result = validate_workflow_batch(rows, source_prefix="fixture:edge")

    assert len(rows) == 7
    assert result["valid"] is False
    assert any(finding["rule_id"] == "DATE-FORMAT" for finding in result["findings"])
    assert any(finding["rule_id"] == "OWNERSHIP-REQUIRED" for finding in result["findings"])
