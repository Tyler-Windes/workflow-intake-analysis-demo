from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any, cast

from jsonschema import Draft202012Validator, FormatChecker  # type: ignore[import-untyped]

from .models import Finding

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SCHEMA_DIR = ROOT / "schemas"
ITEM_ID_PATTERN = re.compile(r"^WF-[0-9]{3}$")
CONTROLLED_SOURCES = {"email", "form", "chat", "api"}
CONTROLLED_PRIORITIES = {"Low", "Medium", "High"}
CONTROLLED_STATUSES = {"Open", "In Progress", "Closed"}
CONTROLLED_IMPACTS = {"Low", "Medium", "High"}
CONTROLLED_SYSTEM_AREAS = {
    "CRM",
    "Data Quality",
    "Identity",
    "Integration",
    "Reporting",
    "Workflow",
}
REQUIRED_TEXT_FIELDS = (
    "item_id",
    "source",
    "submitted_date",
    "request_type",
    "description",
    "reported_priority",
    "normalized_priority",
    "status",
    "customer_impact",
    "system_area",
)


def load_schema(name: str, schema_dir: Path | None = None) -> dict[str, Any]:
    path = (schema_dir or DEFAULT_SCHEMA_DIR) / name
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise TypeError(f"Schema must be a JSON object: {path}")
    return cast(dict[str, Any], value)


def _field_from_schema_error(error: Any) -> str:
    if error.absolute_path:
        return str(list(error.absolute_path)[0])
    if error.validator == "additionalProperties":
        match = re.search(r"\('([^']+)' was unexpected\)", error.message)
        if match:
            return match.group(1)
    if error.validator == "required":
        match = re.search(r"'([^']+)' is a required property", error.message)
        if match:
            return match.group(1)
    return "record"


def schema_findings(
    record: Mapping[str, Any],
    *,
    schema_name: str,
    source_locator: str,
    rule_id: str,
    stage: str,
    schema_dir: Path | None = None,
) -> list[Finding]:
    schema = load_schema(schema_name, schema_dir)
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    item_id = str(record.get("item_id") or "")
    errors = sorted(
        validator.iter_errors(dict(record)),
        key=lambda error: (list(error.absolute_path), error.message),
    )
    return [
        Finding(
            rule_id=rule_id,
            severity="error",
            item_id=item_id,
            source_locator=source_locator,
            field=_field_from_schema_error(error),
            message=f"{schema_name}: {error.message}",
            original_value=error.instance,
            normalized_value=None,
            finding_class="schema",
            stage_provenance=(stage,),
            constraint_id=(
                "/".join(str(part) for part in error.absolute_schema_path) or str(error.validator)
            ),
        )
        for error in errors
    ]


def _blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _valid_date(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        return False
    return parsed.isoformat() == value


def _finding(
    rule_id: str,
    record: Mapping[str, Any],
    locator: str,
    field: str,
    message: str,
    *,
    original_value: Any = None,
    normalized_value: Any = None,
) -> Finding:
    return Finding(
        rule_id=rule_id,
        severity="error",
        item_id=str(record.get("item_id") or ""),
        source_locator=locator,
        field=field,
        message=message,
        original_value=record.get(field) if original_value is None else original_value,
        normalized_value=record.get(field) if normalized_value is None else normalized_value,
        finding_class="domain",
        stage_provenance=("validation",),
    )


def validate_records(
    records: Sequence[Mapping[str, Any]],
    *,
    source_locators: Sequence[str] | None = None,
) -> list[Finding]:
    locators = list(source_locators or [f"record:{index}" for index in range(1, len(records) + 1)])
    if len(locators) != len(records):
        raise ValueError("source locator count must match record count")

    identifiers = [str(record.get("item_id") or "") for record in records]
    identifier_counts = Counter(identifier for identifier in identifiers if identifier)
    identifier_set = set(identifier_counts)
    findings: list[Finding] = []

    for record, locator in zip(records, locators, strict=True):
        item_id = str(record.get("item_id") or "")
        for field in REQUIRED_TEXT_FIELDS:
            if _blank(record.get(field)):
                findings.append(
                    _finding(
                        "REQ-FIELD", record, locator, field, f"Required field is missing: {field}"
                    )
                )

        if item_id and not ITEM_ID_PATTERN.fullmatch(item_id):
            findings.append(
                _finding(
                    "ID-FORMAT", record, locator, "item_id", "Item ID must match WF-999 format"
                )
            )
        if item_id and identifier_counts[item_id] > 1:
            findings.append(
                _finding("BATCH-ID-DUPLICATE", record, locator, "item_id", "Item ID is not unique")
            )
        if record.get("submitted_date") and not _valid_date(record.get("submitted_date")):
            findings.append(
                _finding(
                    "DATE-FORMAT",
                    record,
                    locator,
                    "submitted_date",
                    "Submitted date must be a real ISO YYYY-MM-DD date",
                )
            )

        controlled_checks = (
            ("source", CONTROLLED_SOURCES, "SOURCE-CONTROL"),
            ("normalized_priority", CONTROLLED_PRIORITIES, "PRIORITY-CONTROL"),
            ("status", CONTROLLED_STATUSES, "STATUS-CONTROL"),
            ("customer_impact", CONTROLLED_IMPACTS, "IMPACT-CONTROL"),
            ("system_area", CONTROLLED_SYSTEM_AREAS, "SYSTEM-CONTROL"),
        )
        for field, allowed, rule_id in controlled_checks:
            if record.get(field) not in allowed:
                findings.append(
                    _finding(
                        rule_id,
                        record,
                        locator,
                        field,
                        f"Value is outside the controlled {field} set",
                    )
                )

        missing_info_flag = record.get("missing_info_flag")
        if not isinstance(missing_info_flag, bool):
            findings.append(
                _finding(
                    "BOOL-UNKNOWN",
                    record,
                    locator,
                    "missing_info_flag",
                    "Missing-information flag is unknown and requires human review",
                )
            )
        elif missing_info_flag:
            findings.append(
                _finding(
                    "BOOL-MISSING-INFO",
                    record,
                    locator,
                    "missing_info_flag",
                    "Record is explicitly marked as missing information",
                )
            )

        if record.get("status") in {"Open", "In Progress"} and _blank(record.get("assigned_team")):
            findings.append(
                _finding(
                    "OWNERSHIP-REQUIRED",
                    record,
                    locator,
                    "assigned_team",
                    "Open or in-progress work requires an assigned team",
                )
            )
        if record.get("status") == "Closed" and _blank(record.get("resolution_notes")):
            findings.append(
                _finding(
                    "CLOSURE-NOTES-REQUIRED",
                    record,
                    locator,
                    "resolution_notes",
                    "Closed work requires resolution notes",
                )
            )

        duplicate_of = str(record.get("duplicate_of") or "")
        if duplicate_of:
            if not ITEM_ID_PATTERN.fullmatch(duplicate_of):
                findings.append(
                    _finding(
                        "REF-FORMAT",
                        record,
                        locator,
                        "duplicate_of",
                        "Duplicate target must match WF-999 format",
                    )
                )
            elif duplicate_of == item_id:
                findings.append(
                    _finding(
                        "REF-SELF",
                        record,
                        locator,
                        "duplicate_of",
                        "A record cannot reference itself as a duplicate",
                    )
                )
            elif duplicate_of not in identifier_set:
                findings.append(
                    _finding(
                        "REF-TARGET-MISSING",
                        record,
                        locator,
                        "duplicate_of",
                        "Duplicate target does not exist in the submitted record set",
                    )
                )
            elif identifier_counts[duplicate_of] > 1:
                findings.append(
                    _finding(
                        "REF-TARGET-AMBIGUOUS",
                        record,
                        locator,
                        "duplicate_of",
                        "Duplicate target is ambiguous because its ID is duplicated",
                    )
                )

    return findings
