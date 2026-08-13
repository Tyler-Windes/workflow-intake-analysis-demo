"""Bounded local FastAPI adapter for workflow-item validation."""

from __future__ import annotations

import hashlib
from typing import Any, Literal

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StrictStr,
    model_validator,
)

from workflow_intake import validate_workflow_batch, validate_workflow_item
from workflow_intake.version import __version__


class ClosedModel(BaseModel):
    """Pydantic base that prevents silent contract expansion."""

    model_config = ConfigDict(extra="forbid")


class RawWorkflowItem(ClosedModel):
    """Raw/native JSON representation accepted by the local API."""

    item_id: StrictStr
    source: StrictStr
    submitted_date: StrictStr
    request_type: StrictStr
    description: StrictStr
    reported_priority: StrictStr
    assigned_team: StrictStr | None
    status: StrictStr
    resolution_notes: StrictStr | None
    customer_impact: StrictStr
    system_area: StrictStr
    duplicate_of: StrictStr | None
    missing_info_flag: StrictBool | StrictStr | StrictInt | None = Field(
        description=(
            "Raw boolean representation. The shared core accepts only recognized "
            "true/false forms; missing or unknown values remain invalid/unknown."
        )
    )


class BatchValidationRequest(ClosedModel):
    """Bounded set evaluated together for cross-record rules."""

    items: list[RawWorkflowItem] = Field(min_length=1, max_length=100)


class NormalizedWorkflowItem(ClosedModel):
    """Cleaned and validated record returned by the shared core."""

    source_locator: StrictStr
    item_id: StrictStr
    source: StrictStr
    submitted_date: StrictStr
    request_type: StrictStr
    description: StrictStr
    reported_priority: StrictStr
    normalized_priority: StrictStr
    assigned_team: StrictStr
    status: StrictStr
    resolution_notes: StrictStr
    customer_impact: StrictStr
    system_area: StrictStr
    duplicate_of: StrictStr
    missing_info_flag: StrictBool | None
    human_review_status: Literal["Required", "NotRequired"]
    validation_status: Literal["Valid", "Invalid"]
    validation_issue_count: StrictInt
    validation_issues: list[StrictStr]

    @model_validator(mode="after")
    def validate_state_consistency(self) -> NormalizedWorkflowItem:
        issue_total = len(self.validation_issues)
        if self.validation_issue_count != issue_total:
            raise ValueError("validation_issue_count must equal validation_issues length")
        if self.validation_status == "Valid":
            if self.human_review_status != "NotRequired" or issue_total != 0:
                raise ValueError("valid records cannot require review or contain findings")
        elif self.human_review_status != "Required" or issue_total < 1:
            raise ValueError("invalid records must require review and contain findings")
        return self


class ValidWorkflowItem(NormalizedWorkflowItem):
    """A response record that satisfies the final no-review state."""

    missing_info_flag: Literal[False]
    human_review_status: Literal["NotRequired"]
    validation_status: Literal["Valid"]
    validation_issue_count: Literal[0]
    validation_issues: list[StrictStr] = Field(max_length=0)


class ReviewWorkflowItem(NormalizedWorkflowItem):
    """A retained response record that requires human review."""

    human_review_status: Literal["Required"]
    validation_status: Literal["Invalid"]
    validation_issue_count: StrictInt = Field(ge=1)
    validation_issues: list[StrictStr] = Field(min_length=1)


class Finding(ClosedModel):
    """Structured normalization or validation finding."""

    finding_id: StrictStr
    rule_id: StrictStr
    severity: Literal["error", "warning"]
    finding_class: Literal["domain", "schema"]
    stage_provenance: list[StrictStr]
    event_count: StrictInt
    constraint_id: StrictStr | None
    item_id: StrictStr
    source_locator: StrictStr
    field: StrictStr
    message: StrictStr
    original_value: Any = None
    normalized_value: Any = None


class TraceabilityEntry(ClosedModel):
    """Raw-to-normalized-to-validation lineage emitted by the core."""

    item_id: StrictStr
    source_locator: StrictStr
    input_row: StrictInt | None
    field: StrictStr
    original_value: Any = None
    normalized_value: Any = None
    transformation_rule_id: StrictStr
    validation_rule_ids: list[StrictStr]
    finding_ids: list[StrictStr]
    finding_event_provenance: list[StrictStr]
    finding: StrictStr
    output_record_identity: StrictStr


class ErrorDetail(ClosedModel):
    code: StrictStr
    message: StrictStr
    findings: list[Finding]


class ErrorResponse(ClosedModel):
    status: Literal["invalid"]
    human_review_required: Literal[True]
    error: ErrorDetail
    traceability: list[TraceabilityEntry]
    review_records: list[ReviewWorkflowItem]


class HealthResponse(ClosedModel):
    status: Literal["ok"] = "ok"
    service: Literal["Workflow Intake local validation API"] = (
        "Workflow Intake local validation API"
    )
    production_ready: Literal[False] = False
    persistent_storage: Literal[False] = False
    authentication: Literal[False] = False


class SingleValidationResponse(ClosedModel):
    status: Literal["valid"]
    human_review_required: Literal[False]
    record: ValidWorkflowItem
    findings: list[Finding] = Field(max_length=0)
    traceability: list[TraceabilityEntry]


class BatchSummary(ClosedModel):
    input_count: StrictInt = Field(ge=1)
    valid_record_count: StrictInt = Field(ge=1)
    human_review_required_count: Literal[0]


class BatchValidationResponse(ClosedModel):
    status: Literal["valid"]
    human_review_required: Literal[False]
    records: list[ValidWorkflowItem] = Field(min_length=1)
    findings: list[Finding] = Field(max_length=0)
    traceability: list[TraceabilityEntry]
    summary: BatchSummary

    @model_validator(mode="after")
    def validate_summary_counts(self) -> BatchValidationResponse:
        if self.summary.input_count != len(self.records):
            raise ValueError("summary input_count must equal records length")
        if self.summary.valid_record_count != len(self.records):
            raise ValueError("summary valid_record_count must equal records length")
        return self


ERROR_RESPONSES: dict[int | str, dict[str, Any]] = {
    400: {"model": ErrorResponse, "description": "Malformed JSON"},
    415: {"model": ErrorResponse, "description": "Unsupported media type"},
    422: {
        "model": ErrorResponse,
        "description": "Request, record, or cross-record validation failed",
    },
    500: {"model": ErrorResponse, "description": "Unexpected local error"},
}


app = FastAPI(
    title="Workflow Intake Local Validation API",
    summary="Local workflow-intake normalization and validation interface.",
    description=(
        "A local FastAPI interface over the same normalization and validation core "
        "used by the batch workflow."
    ),
    version=__version__,
    openapi_version="3.1.0",
    docs_url="/docs",
    redoc_url=None,
)


def _json_safe(value: Any) -> Any:
    """Return only a bounded scalar for a request finding."""

    if isinstance(value, str) and len(value) <= 200:
        return value
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return None


def _finding_from_request_error(error: dict[str, Any]) -> dict[str, Any]:
    location = [str(part) for part in error.get("loc", ()) if part not in {"body", "query", "path"}]
    source_locator = "api:request"
    field_location = location
    if len(location) >= 2 and location[0] == "items" and location[1].isdigit():
        source_locator = f"api:batch:{int(location[1]) + 1}"
        field_location = location[2:]
    field = ".".join(field_location) or "request_body"
    error_type = str(error.get("type", ""))
    if error_type == "missing":
        rule_id = "REQ-MISSING"
        message = "Field is required."
    elif error_type == "extra_forbidden":
        rule_id = "REQ-EXTRA"
        message = "Field is not allowed by the request contract."
    else:
        rule_id = "TYPE-INVALID"
        message = "Value does not match the request contract."
    finding_identity = f"{source_locator}|{field}|{rule_id}|request|{error_type}"
    finding_digest = hashlib.sha256(finding_identity.encode("utf-8")).hexdigest()[:16].upper()
    return {
        "finding_id": f"FIND-{finding_digest}",
        "rule_id": rule_id,
        "severity": "error",
        "finding_class": "schema",
        "stage_provenance": ["request"],
        "event_count": 1,
        "constraint_id": error_type or None,
        "item_id": "",
        "source_locator": source_locator,
        "field": field,
        "message": message,
        "original_value": _json_safe(error.get("input")),
        "normalized_value": None,
    }


def _error_response(
    *,
    status_code: int,
    code: str,
    message: str,
    findings: list[dict[str, Any]] | None = None,
    traceability: list[dict[str, Any]] | None = None,
    review_records: list[dict[str, Any]] | None = None,
) -> JSONResponse:
    payload = ErrorResponse.model_validate(
        {
            "status": "invalid",
            "human_review_required": True,
            "error": {
                "code": code,
                "message": message,
                "findings": findings or [],
            },
            "traceability": traceability or [],
            "review_records": review_records or [],
        }
    )
    return JSONResponse(status_code=status_code, content=payload.model_dump(mode="json"))


def _call_core_single(record: dict[str, Any]) -> dict[str, Any]:
    """Localized adapter to the public core interface."""

    return validate_workflow_item(record, source_locator="api:request")


def _call_core_batch(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Localized adapter to the public core interface."""

    return validate_workflow_batch(records, source_prefix="api:batch")


@app.middleware("http")
async def require_json_media_type(request: Request, call_next: Any) -> Any:
    if request.method == "POST" and request.url.path in {
        "/workflow-items/validate",
        "/workflow-items/batch-validate",
    }:
        media_type = request.headers.get("content-type", "").split(";", 1)[0].strip()
        if media_type.lower() != "application/json":
            return _error_response(
                status_code=415,
                code="UNSUPPORTED_MEDIA_TYPE",
                message="Send the request body as application/json.",
            )
    return await call_next(request)


@app.exception_handler(RequestValidationError)
async def request_validation_error_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    del request
    errors = exc.errors()
    if any(error.get("type") == "json_invalid" for error in errors):
        return _error_response(
            status_code=400,
            code="MALFORMED_JSON",
            message="The request body is not valid JSON.",
        )
    return _error_response(
        status_code=422,
        code="REQUEST_SCHEMA_INVALID",
        message="The request body does not match the API contract.",
        findings=[_finding_from_request_error(error) for error in errors],
    )


@app.exception_handler(Exception)
async def unexpected_error_handler(request: Request, exc: Exception) -> JSONResponse:
    del request, exc
    return _error_response(
        status_code=500,
        code="INTERNAL_ERROR",
        message="The local validation request could not be completed.",
    )


@app.get(
    "/health",
    response_model=HealthResponse,
    response_model_exclude_none=True,
    tags=["local-status"],
)
def health() -> HealthResponse:
    """Return process availability and declared service capabilities."""

    return HealthResponse()


@app.post(
    "/workflow-items/validate",
    response_model=SingleValidationResponse,
    responses=ERROR_RESPONSES,
    tags=["workflow-validation"],
)
def validate_single_workflow_item(
    request: RawWorkflowItem,
) -> SingleValidationResponse | JSONResponse:
    result = _call_core_single(request.model_dump(mode="json"))
    if not result["valid"]:
        return _error_response(
            status_code=422,
            code="VALIDATION_FAILED",
            message="The workflow item failed validation.",
            findings=result["findings"],
            traceability=result["traceability"],
            review_records=[result["record"]],
        )

    record = result["record"]
    return SingleValidationResponse.model_validate(
        {
            "status": "valid",
            "human_review_required": record["human_review_status"] == "Required",
            "record": record,
            "findings": result["findings"],
            "traceability": result["traceability"],
        }
    )


@app.post(
    "/workflow-items/batch-validate",
    response_model=BatchValidationResponse,
    responses=ERROR_RESPONSES,
    tags=["workflow-validation"],
)
def validate_workflow_item_batch(
    request: BatchValidationRequest,
) -> BatchValidationResponse | JSONResponse:
    result = _call_core_batch([item.model_dump(mode="json") for item in request.items])
    if not result["valid"]:
        return _error_response(
            status_code=422,
            code="BATCH_VALIDATION_FAILED",
            message="The workflow-item batch failed validation.",
            findings=result["findings"],
            traceability=result["traceability"],
            review_records=[
                record for record in result["records"] if record["validation_status"] == "Invalid"
            ],
        )

    records = result["records"]
    review_count = sum(record["human_review_status"] == "Required" for record in records)
    return BatchValidationResponse.model_validate(
        {
            "status": "valid",
            "human_review_required": review_count > 0,
            "records": records,
            "findings": result["findings"],
            "traceability": result["traceability"],
            "summary": {
                "input_count": len(request.items),
                "valid_record_count": len(records),
                "human_review_required_count": review_count,
            },
        }
    )


def run() -> None:
    """Start the bounded loopback demonstration from the project entry point."""

    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)
