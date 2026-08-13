from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_DIR = ROOT / "schemas"
SCHEMA_PATH = ROOT / "schemas" / "validated_workflow_item.schema.json"


def valid_record() -> dict[str, object]:
    return {
        "source_locator": "fixture:state:1",
        "item_id": "WF-901",
        "source": "email",
        "submitted_date": "2026-08-10",
        "request_type": "Access Issue",
        "description": "Synthetic valid schema state.",
        "reported_priority": "High",
        "normalized_priority": "High",
        "assigned_team": "Support",
        "status": "Open",
        "resolution_notes": "",
        "customer_impact": "Medium",
        "system_area": "Reporting",
        "duplicate_of": "",
        "missing_info_flag": False,
        "human_review_status": "NotRequired",
        "validation_status": "Valid",
        "validation_issue_count": 0,
        "validation_issues": [],
    }


def validator() -> Draft202012Validator:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema, format_checker=FormatChecker())


def response_validator() -> Draft202012Validator:
    registry = Registry()
    for path in SCHEMA_DIR.glob("*.schema.json"):
        schema = json.loads(path.read_text(encoding="utf-8"))
        registry = registry.with_resource(schema["$id"], Resource.from_contents(schema))
    schema = json.loads(
        (SCHEMA_DIR / "api_validation_response.schema.json").read_text(encoding="utf-8")
    )
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(
        schema,
        registry=registry,
        format_checker=FormatChecker(),
    )


def test_valid_and_review_states_pass_their_conditional_contracts() -> None:
    valid = valid_record()
    validator().validate(valid)

    review = deepcopy(valid)
    review.update(
        {
            "item_id": "BAD-ID",
            "source": "Needs Review",
            "validation_status": "Invalid",
            "human_review_status": "Required",
            "validation_issue_count": 1,
            "validation_issues": ["ID-FORMAT: Item ID is malformed"],
        }
    )
    validator().validate(review)


@pytest.mark.parametrize(
    "updates",
    [
        {"human_review_status": "Required"},
        {"validation_issue_count": 1},
        {"validation_issues": ["unexpected finding"]},
        {"missing_info_flag": True},
        {"source": "Needs Review"},
        {"assigned_team": ""},
    ],
)
def test_incoherent_valid_states_fail(updates: dict[str, object]) -> None:
    record = valid_record()
    record.update(updates)
    assert list(validator().iter_errors(record))


@pytest.mark.parametrize(
    "updates",
    [
        {"human_review_status": "NotRequired"},
        {"validation_issue_count": 0},
        {"validation_issues": []},
    ],
)
def test_incoherent_review_states_fail(updates: dict[str, object]) -> None:
    record = valid_record()
    record.update(
        {
            "validation_status": "Invalid",
            "human_review_status": "Required",
            "validation_issue_count": 1,
            "validation_issues": ["SOURCE-CONTROL: Source is unsupported"],
        }
    )
    record.update(updates)
    assert list(validator().iter_errors(record))


def test_valid_closed_state_requires_notes() -> None:
    record = valid_record()
    record.update({"status": "Closed", "resolution_notes": ""})
    assert list(validator().iter_errors(record))


def test_api_response_schema_narrows_success_and_review_record_states() -> None:
    valid = valid_record()
    success = {
        "status": "valid",
        "human_review_required": False,
        "record": valid,
        "findings": [],
        "traceability": [],
    }
    response_validator().validate(success)

    review = deepcopy(valid)
    review.update(
        {
            "validation_status": "Invalid",
            "human_review_status": "Required",
            "validation_issue_count": 1,
            "validation_issues": ["SOURCE-CONTROL [FIND-1]: unsupported source"],
        }
    )
    invalid_success = deepcopy(success)
    invalid_success["record"] = review
    assert list(response_validator().iter_errors(invalid_success))

    error = {
        "status": "invalid",
        "human_review_required": True,
        "error": {"code": "VALIDATION_FAILED", "message": "review", "findings": []},
        "traceability": [],
        "review_records": [review],
    }
    response_validator().validate(error)
    error["review_records"] = [valid]
    assert list(response_validator().iter_errors(error))
