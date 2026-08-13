from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from .models import CLEANED_FIELDS, CleaningResult, Finding, TraceEntry

PRIORITY_MAP = {
    "urgent": "High",
    "asap": "High",
    "p1": "High",
    "high": "High",
    "p2": "Medium",
    "medium": "Medium",
    "med": "Medium",
    "p3": "Low",
    "low": "Low",
}
STATUS_MAP = {
    "open": "Open",
    "in progress": "In Progress",
    "in-progress": "In Progress",
    "closed": "Closed",
}
SYSTEM_AREA_MAP = {
    "crm": "CRM",
    "reporting": "Reporting",
    "integration": "Integration",
    "identity": "Identity",
    "workflow": "Workflow",
    "data quality": "Data Quality",
}
IMPACT_MAP = {"high": "High", "medium": "Medium", "med": "Medium", "low": "Low"}
SOURCE_MAP = {"email": "email", "form": "form", "chat": "chat", "api": "api"}
TRUE_VALUES = {"true", "yes", "1"}
FALSE_VALUES = {"false", "no", "0"}


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    return str(value).strip()


def _mapped(value: Any, mapping: Mapping[str, str]) -> str:
    return mapping.get(_text(value).casefold(), "Needs Review")


def normalize_priority(value: Any) -> str:
    return _mapped(value, PRIORITY_MAP)


def normalize_status(value: Any) -> str:
    return _mapped(value, STATUS_MAP)


def normalize_system_area(value: Any) -> str:
    return _mapped(value, SYSTEM_AREA_MAP)


def normalize_customer_impact(value: Any) -> str:
    return _mapped(value, IMPACT_MAP)


def normalize_source(value: Any) -> str:
    return _mapped(value, SOURCE_MAP)


def normalize_bool(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    cleaned = _text(value).casefold()
    if cleaned in TRUE_VALUES:
        return True
    if cleaned in FALSE_VALUES:
        return False
    return None


def normalize_record(
    record: Mapping[str, Any],
    *,
    source_locator: str = "record:1",
    input_row: int | None = None,
) -> CleaningResult:
    original_item_id = record.get("item_id")
    item_id = _text(original_item_id)
    output_identity = item_id or f"UNRESOLVED:{source_locator}"

    cleaned: dict[str, Any] = {
        "item_id": item_id,
        "source": normalize_source(record.get("source")),
        "submitted_date": _text(record.get("submitted_date")),
        "request_type": _text(record.get("request_type")),
        "description": _text(record.get("description")),
        "reported_priority": _text(record.get("reported_priority")),
        "normalized_priority": normalize_priority(record.get("reported_priority")),
        "assigned_team": _text(record.get("assigned_team")),
        "status": normalize_status(record.get("status")),
        "resolution_notes": _text(record.get("resolution_notes")),
        "customer_impact": normalize_customer_impact(record.get("customer_impact")),
        "system_area": normalize_system_area(record.get("system_area")),
        "duplicate_of": _text(record.get("duplicate_of")),
        "missing_info_flag": normalize_bool(record.get("missing_info_flag")),
    }

    rule_sources = {
        "item_id": ("item_id", "COPY-TRIM"),
        "source": ("source", "NORM-SOURCE"),
        "submitted_date": ("submitted_date", "COPY-TRIM"),
        "request_type": ("request_type", "COPY-TRIM"),
        "description": ("description", "COPY-TRIM"),
        "reported_priority": ("reported_priority", "COPY-TRIM"),
        "normalized_priority": ("reported_priority", "NORM-PRIORITY"),
        "assigned_team": ("assigned_team", "COPY-TRIM"),
        "status": ("status", "NORM-STATUS"),
        "resolution_notes": ("resolution_notes", "COPY-TRIM"),
        "customer_impact": ("customer_impact", "NORM-CUSTOMER-IMPACT"),
        "system_area": ("system_area", "NORM-SYSTEM-AREA"),
        "duplicate_of": ("duplicate_of", "COPY-TRIM"),
        "missing_info_flag": ("missing_info_flag", "NORM-BOOLEAN"),
    }

    findings: list[Finding] = []
    unknown_controls = (
        ("source", "SOURCE-CONTROL", "Source is missing or not controlled"),
        ("normalized_priority", "PRIORITY-CONTROL", "Priority is missing or not recognized"),
        ("status", "STATUS-CONTROL", "Status is missing or not recognized"),
        ("customer_impact", "IMPACT-CONTROL", "Customer impact is missing or not recognized"),
        ("system_area", "SYSTEM-CONTROL", "System area is missing or not recognized"),
    )
    for field, rule_id, message in unknown_controls:
        if cleaned[field] == "Needs Review":
            source_field = rule_sources[field][0]
            findings.append(
                Finding(
                    rule_id=rule_id,
                    severity="error",
                    item_id=item_id,
                    source_locator=source_locator,
                    field=field,
                    message=message,
                    original_value=record.get(source_field),
                    normalized_value=cleaned[field],
                    finding_class="domain",
                    stage_provenance=("normalization",),
                )
            )

    if cleaned["missing_info_flag"] is None:
        findings.append(
            Finding(
                rule_id="BOOL-UNKNOWN",
                severity="error",
                item_id=item_id,
                source_locator=source_locator,
                field="missing_info_flag",
                message="Missing or unrecognized boolean was preserved as unknown",
                original_value=record.get("missing_info_flag"),
                normalized_value=None,
                finding_class="domain",
                stage_provenance=("normalization",),
            )
        )

    traceability = []
    for field in CLEANED_FIELDS:
        source_field, rule_id = rule_sources[field]
        traceability.append(
            TraceEntry(
                item_id=item_id,
                source_locator=source_locator,
                input_row=input_row,
                field=field,
                original_value=record.get(source_field),
                normalized_value=cleaned[field],
                transformation_rule_id=rule_id,
                output_record_identity=output_identity,
            )
        )

    return CleaningResult([cleaned], findings, traceability)


def normalize_records(
    records: Sequence[Mapping[str, Any]],
    *,
    source_locators: Sequence[str] | None = None,
    input_rows: Sequence[int | None] | None = None,
) -> CleaningResult:
    locators = list(source_locators or [f"record:{index}" for index in range(1, len(records) + 1)])
    rows = list(input_rows or [None] * len(records))
    if len(locators) != len(records) or len(rows) != len(records):
        raise ValueError("source locator and input row counts must match record count")

    cleaned_records: list[dict[str, Any]] = []
    findings: list[Finding] = []
    traceability: list[TraceEntry] = []
    for record, locator, input_row in zip(records, locators, rows, strict=True):
        result = normalize_record(record, source_locator=locator, input_row=input_row)
        cleaned_records.extend(result.records)
        findings.extend(result.findings)
        traceability.extend(result.traceability)
    return CleaningResult(cleaned_records, findings, traceability)
