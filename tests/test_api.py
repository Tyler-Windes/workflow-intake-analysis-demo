from __future__ import annotations

import json
import sys
from copy import deepcopy
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from workflow_intake.api import app  # noqa: E402

client = TestClient(app, raise_server_exceptions=False)


def valid_item(item_id: str = "WF-901") -> dict[str, object]:
    return {
        "item_id": item_id,
        "source": "email",
        "submitted_date": "2026-08-10",
        "request_type": "Access Issue",
        "description": "Analyst cannot access the synthetic reporting workspace.",
        "reported_priority": "urgent",
        "assigned_team": "Support",
        "status": "in progress",
        "resolution_notes": None,
        "customer_impact": "Medium",
        "system_area": "reporting",
        "duplicate_of": None,
        "missing_info_flag": "false",
    }


def findings(response_body: dict[str, object]) -> list[dict[str, object]]:
    error = response_body["error"]
    assert isinstance(error, dict)
    result = error["findings"]
    assert isinstance(result, list)
    return result


def test_health_is_local_and_does_not_claim_production_readiness() -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "Workflow Intake local validation API",
        "production_ready": False,
        "persistent_storage": False,
        "authentication": False,
    }


def test_valid_single_record_is_normalized_by_shared_core() -> None:
    response = client.post("/workflow-items/validate", json=valid_item())

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "valid"
    assert body["human_review_required"] is False
    assert body["findings"] == []
    assert body["record"]["item_id"] == "WF-901"
    assert body["record"]["normalized_priority"] == "High"
    assert body["record"]["status"] == "In Progress"
    assert body["record"]["system_area"] == "Reporting"
    assert body["record"]["missing_info_flag"] is False
    assert isinstance(body["traceability"], list)


def test_unknown_boolean_returns_explicit_422_and_never_becomes_true() -> None:
    item = valid_item("WF-902")
    item["missing_info_flag"] = "sometimes"

    response = client.post("/workflow-items/validate", json=item)

    assert response.status_code == 422
    body = response.json()
    assert body["status"] == "invalid"
    assert body["human_review_required"] is True
    assert body["error"]["code"] == "VALIDATION_FAILED"
    boolean_findings = [
        finding for finding in findings(body) if str(finding["rule_id"]).startswith("BOOL-")
    ]
    assert boolean_findings
    assert boolean_findings[0]["original_value"] == "sometimes"
    assert boolean_findings[0].get("normalized_value") is not True


def test_missing_required_field_returns_field_specific_422() -> None:
    item = valid_item("WF-903")
    del item["description"]

    response = client.post("/workflow-items/validate", json=item)

    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "REQUEST_SCHEMA_INVALID"
    assert any(finding["field"] == "description" for finding in findings(body))


def test_extra_request_field_is_rejected() -> None:
    item = valid_item("WF-904")
    item["uncontrolled_field"] = "not allowed"

    response = client.post("/workflow-items/validate", json=item)

    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "REQUEST_SCHEMA_INVALID"
    assert any(finding["field"] == "uncontrolled_field" for finding in findings(body))


def test_batch_reference_resolution_is_row_order_independent() -> None:
    duplicate = valid_item("WF-911")
    duplicate["duplicate_of"] = "WF-912"
    duplicate["description"] = "Synthetic duplicate points to a later batch row."
    target = valid_item("WF-912")

    response = client.post("/workflow-items/batch-validate", json={"items": [duplicate, target]})

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "valid"
    assert body["human_review_required"] is False
    assert [record["item_id"] for record in body["records"]] == [
        "WF-911",
        "WF-912",
    ]


def test_batch_missing_duplicate_target_returns_referential_422() -> None:
    item = valid_item("WF-913")
    item["duplicate_of"] = "WF-999"

    response = client.post("/workflow-items/batch-validate", json={"items": [item]})

    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "BATCH_VALIDATION_FAILED"
    assert any(str(finding["rule_id"]).startswith("REF-") for finding in findings(body))


def test_batch_duplicate_ids_and_self_reference_are_rejected() -> None:
    first = valid_item("WF-914")
    second = deepcopy(first)
    second["description"] = "Second record deliberately reuses the identifier."

    duplicate_response = client.post(
        "/workflow-items/batch-validate", json={"items": [first, second]}
    )
    assert duplicate_response.status_code == 422
    assert any(
        str(finding["rule_id"]).startswith(("BATCH-", "REF-", "ID-"))
        for finding in findings(duplicate_response.json())
    )

    self_reference = valid_item("WF-915")
    self_reference["duplicate_of"] = "WF-915"
    self_response = client.post("/workflow-items/batch-validate", json={"items": [self_reference]})
    assert self_response.status_code == 422
    assert any(
        str(finding["rule_id"]).startswith("REF-") for finding in findings(self_response.json())
    )


def test_empty_batch_and_wrong_top_level_shape_are_rejected() -> None:
    empty = client.post("/workflow-items/batch-validate", json={"items": []})
    assert empty.status_code == 422
    assert empty.json()["error"]["code"] == "REQUEST_SCHEMA_INVALID"

    wrong_shape = client.post("/workflow-items/batch-validate", json=[])
    assert wrong_shape.status_code == 422
    assert wrong_shape.json()["error"]["code"] == "REQUEST_SCHEMA_INVALID"


def test_malformed_json_and_unsupported_media_type_are_useful_4xx() -> None:
    malformed = client.post(
        "/workflow-items/validate",
        content="{",
        headers={"Content-Type": "application/json"},
    )
    assert malformed.status_code == 400
    assert malformed.json()["error"]["code"] == "MALFORMED_JSON"

    unsupported = client.post(
        "/workflow-items/validate",
        content=json.dumps(valid_item()),
        headers={"Content-Type": "text/plain"},
    )
    assert unsupported.status_code == 415
    assert unsupported.json()["error"]["code"] == "UNSUPPORTED_MEDIA_TYPE"


def test_error_responses_do_not_expose_private_paths_or_tracebacks() -> None:
    item = valid_item("WF-916")
    item["missing_info_flag"] = "not-a-boolean"

    response_text = client.post("/workflow-items/validate", json=item).text.lower()

    assert "traceback" not in response_text
    assert "private_workspace" not in response_text
    assert "\\users\\" not in response_text
    assert "password" not in response_text
    assert "token" not in response_text
