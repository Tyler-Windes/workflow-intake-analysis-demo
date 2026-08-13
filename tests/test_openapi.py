from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from openapi_spec_validator import validate

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from workflow_intake.api import app  # noqa: E402

OPENAPI_PATH = ROOT / "openapi" / "openapi.json"


def canonical_document_bytes(document: dict[str, Any]) -> bytes:
    return (json.dumps(document, indent=2, sort_keys=True) + "\n").encode("utf-8")


def checked_in_document() -> dict[str, Any]:
    return json.loads(OPENAPI_PATH.read_text(encoding="utf-8"))


def test_openapi_is_31_and_matches_the_running_application() -> None:
    document = checked_in_document()

    assert document["openapi"].startswith("3.1.")
    validate(document)
    assert canonical_document_bytes(document) == canonical_document_bytes(app.openapi())
    assert OPENAPI_PATH.read_bytes() == canonical_document_bytes(document)


def test_openapi_contains_the_complete_bounded_endpoint_surface() -> None:
    document = checked_in_document()

    assert set(document["paths"]) == {
        "/health",
        "/workflow-items/validate",
        "/workflow-items/batch-validate",
    }
    assert set(document["paths"]["/health"]) == {"get"}
    assert set(document["paths"]["/workflow-items/validate"]) == {"post"}
    assert set(document["paths"]["/workflow-items/batch-validate"]) == {"post"}

    for path in (
        "/workflow-items/validate",
        "/workflow-items/batch-validate",
    ):
        responses = document["paths"][path]["post"]["responses"]
        assert {"200", "400", "415", "422", "500"}.issubset(responses)


def test_request_and_response_models_are_closed_and_boolean_is_explicit() -> None:
    document = checked_in_document()
    schemas = document["components"]["schemas"]

    for schema_name in (
        "RawWorkflowItem",
        "BatchValidationRequest",
        "ValidWorkflowItem",
        "ReviewWorkflowItem",
        "Finding",
        "ErrorDetail",
        "ErrorResponse",
        "SingleValidationResponse",
        "BatchValidationResponse",
        "HealthResponse",
    ):
        assert schema_name in schemas
        assert schemas[schema_name].get("additionalProperties") is False

    raw_boolean = schemas["RawWorkflowItem"]["properties"]["missing_info_flag"]
    serialized_boolean = json.dumps(raw_boolean)
    assert '"boolean"' in serialized_boolean
    assert '"string"' in serialized_boolean
    assert '"null"' in serialized_boolean

    normalized_boolean = schemas["ReviewWorkflowItem"]["properties"]["missing_info_flag"]
    serialized_normalized = json.dumps(normalized_boolean)
    assert '"boolean"' in serialized_normalized
    assert '"null"' in serialized_normalized
    assert '"string"' not in serialized_normalized

    assert {
        "missing_info_flag",
        "human_review_status",
        "validation_status",
        "validation_issue_count",
        "validation_issues",
    } <= set(schemas["ValidWorkflowItem"]["required"])
    assert {"human_review_status", "validation_status"} <= set(
        schemas["ReviewWorkflowItem"]["required"]
    )
    assert {"status", "human_review_required", "record", "findings", "traceability"} <= set(
        schemas["SingleValidationResponse"]["required"]
    )
    assert {"status", "human_review_required", "error", "traceability", "review_records"} <= set(
        schemas["ErrorResponse"]["required"]
    )


def test_openapi_has_no_auth_production_server_or_private_path() -> None:
    document = checked_in_document()
    serialized = json.dumps(document).lower()

    assert "securityschemes" not in serialized
    assert document.get("servers", []) == []
    assert "private_workspace" not in serialized
    assert "c:\\users" not in serialized
    production_ready = document["components"]["schemas"]["HealthResponse"]["properties"][
        "production_ready"
    ]
    assert production_ready["const"] is False
    assert production_ready["default"] is False


def test_openapi_generation_is_byte_deterministic() -> None:
    first = canonical_document_bytes(app.openapi())
    app.openapi_schema = None
    second = canonical_document_bytes(app.openapi())

    assert first == second
