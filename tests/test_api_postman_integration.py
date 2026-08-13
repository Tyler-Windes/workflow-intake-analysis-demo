from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from workflow_intake.api import ErrorResponse, SingleValidationResponse, app

ROOT = Path(__file__).resolve().parents[1]
COLLECTION_PATH = ROOT / "postman" / "workflow-intake.postman_collection.json"
client = TestClient(app, raise_server_exceptions=False)


def valid_item(item_id: str) -> dict[str, object]:
    return {
        "item_id": item_id,
        "source": "email",
        "submitted_date": "2026-08-10",
        "request_type": "Access Issue",
        "description": "Synthetic API verification record.",
        "reported_priority": "High",
        "assigned_team": "Support",
        "status": "Open",
        "resolution_notes": None,
        "customer_impact": "Medium",
        "system_area": "Reporting",
        "duplicate_of": None,
        "missing_info_flag": False,
    }


def test_api_returns_one_canonical_domain_finding_and_retains_review_record() -> None:
    item = valid_item("WF-951")
    item["source"] = "fax"
    response = client.post("/workflow-items/validate", json=item)

    assert response.status_code == 422
    body = response.json()
    source_findings = [
        finding
        for finding in body["error"]["findings"]
        if finding["rule_id"] == "SOURCE-CONTROL" and finding["finding_class"] == "domain"
    ]
    assert len(source_findings) == 1
    assert source_findings[0]["event_count"] >= 2
    assert len(source_findings[0]["stage_provenance"]) >= 2
    assert body["review_records"][0]["source_locator"] == "api:request"
    assert body["review_records"][0]["validation_status"] == "Invalid"
    assert body["review_records"][0]["human_review_status"] == "Required"
    assert any(entry["source_locator"] == "api:request" for entry in body["traceability"])


def test_api_forward_reference_batch_remains_order_independent() -> None:
    duplicate = valid_item("WF-952")
    duplicate["duplicate_of"] = "WF-953"
    target = valid_item("WF-953")
    response = client.post("/workflow-items/batch-validate", json={"items": [duplicate, target]})

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "valid"
    assert [record["source_locator"] for record in body["records"]] == [
        "api:batch:1",
        "api:batch:2",
    ]


def test_api_mixed_batch_returns_only_invalid_records_in_review_surface() -> None:
    valid = valid_item("WF-954")
    invalid = valid_item("WF-955")
    invalid["source"] = "fax"

    response = client.post("/workflow-items/batch-validate", json={"items": [valid, invalid]})

    assert response.status_code == 422
    body = response.json()
    assert [record["source_locator"] for record in body["review_records"]] == ["api:batch:2"]
    assert all(record["validation_status"] == "Invalid" for record in body["review_records"])


def test_api_response_models_reject_review_state_on_success_and_valid_state_on_error() -> None:
    success = client.post("/workflow-items/validate", json=valid_item("WF-956")).json()
    malformed_success = deepcopy(success)
    malformed_success["human_review_required"] = True
    with pytest.raises(ValidationError):
        SingleValidationResponse.model_validate(malformed_success)

    invalid = valid_item("WF-957")
    invalid["source"] = "fax"
    error = client.post("/workflow-items/validate", json=invalid).json()
    malformed_error = deepcopy(error)
    malformed_error["review_records"] = [success["record"]]
    with pytest.raises(ValidationError):
        ErrorResponse.model_validate(malformed_error)


def test_batch_request_shape_error_uses_the_specific_batch_locator() -> None:
    first = valid_item("WF-958")
    second = valid_item("WF-959")
    del second["description"]

    response = client.post("/workflow-items/batch-validate", json={"items": [first, second]})

    assert response.status_code == 422
    findings = response.json()["error"]["findings"]
    assert any(
        finding["source_locator"] == "api:batch:2" and finding["field"] == "description"
        for finding in findings
    )


def test_batch_request_finding_identity_is_unique_by_locator_and_stable() -> None:
    first = valid_item("WF-960")
    second = valid_item("WF-961")
    del first["description"]
    del second["description"]
    payload = {"items": [first, second]}

    first_response = client.post("/workflow-items/batch-validate", json=payload).json()
    second_response = client.post("/workflow-items/batch-validate", json=payload).json()
    first_findings = first_response["error"]["findings"]
    second_findings = second_response["error"]["findings"]

    assert [finding["source_locator"] for finding in first_findings] == [
        "api:batch:1",
        "api:batch:2",
    ]
    assert len({finding["finding_id"] for finding in first_findings}) == 2
    assert [finding["finding_id"] for finding in first_findings] == [
        finding["finding_id"] for finding in second_findings
    ]


def test_postman_collection_contains_identity_and_forward_reference_cases() -> None:
    collection = json.loads(COLLECTION_PATH.read_text(encoding="utf-8"))
    items = {item["name"]: item for item in collection["item"]}
    assert "Reject unknown source once and retain review record" in items
    assert "Validate forward-reference batch" in items
    for name in (
        "Reject unknown source once and retain review record",
        "Validate forward-reference batch",
    ):
        scripts = "\n".join(
            line
            for event in items[name]["event"]
            if event["listen"] == "test"
            for line in event["script"]["exec"]
        )
        assert "pm.response.json()" in scripts
