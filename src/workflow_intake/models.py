from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from typing import Any

RAW_FIELDS = (
    "item_id",
    "source",
    "submitted_date",
    "request_type",
    "description",
    "reported_priority",
    "assigned_team",
    "status",
    "resolution_notes",
    "customer_impact",
    "system_area",
    "duplicate_of",
    "missing_info_flag",
)

CLEANED_FIELDS = (
    "item_id",
    "source",
    "submitted_date",
    "request_type",
    "description",
    "reported_priority",
    "normalized_priority",
    "assigned_team",
    "status",
    "resolution_notes",
    "customer_impact",
    "system_area",
    "duplicate_of",
    "missing_info_flag",
)

VALIDATED_FIELDS = (
    ("source_locator",)
    + CLEANED_FIELDS
    + (
        "human_review_status",
        "validation_status",
        "validation_issue_count",
        "validation_issues",
    )
)


@dataclass(frozen=True)
class Finding:
    rule_id: str
    severity: str
    item_id: str
    source_locator: str
    field: str
    message: str
    original_value: Any = None
    normalized_value: Any = None
    finding_class: str = "domain"
    stage_provenance: tuple[str, ...] = ()
    event_count: int = 1
    constraint_id: str = ""

    @property
    def identity_key(self) -> tuple[str, ...]:
        """Return the stable, message-independent identity for this finding."""

        stage = self.stage_provenance[0] if self.finding_class == "schema" else ""
        constraint = self.constraint_id if self.finding_class == "schema" else ""
        return (
            self.source_locator,
            self.item_id,
            self.field,
            self.rule_id,
            self.finding_class,
            stage,
            constraint,
        )

    @property
    def finding_id(self) -> str:
        """Return a stable identifier derived only from the canonical identity contract."""

        payload = json.dumps(self.identity_key, ensure_ascii=True, separators=(",", ":"))
        digest = hashlib.sha256(payload.encode("utf-8")).hexdigest().upper()
        return f"FIND-{digest}"

    def as_dict(self) -> dict[str, Any]:
        return {
            "finding_id": self.finding_id,
            "rule_id": self.rule_id,
            "severity": self.severity,
            "item_id": self.item_id,
            "source_locator": self.source_locator,
            "field": self.field,
            "finding_class": self.finding_class,
            "stage_provenance": list(self.stage_provenance),
            "event_count": self.event_count,
            "constraint_id": self.constraint_id,
            "message": self.message,
            "original_value": self.original_value,
            "normalized_value": self.normalized_value,
        }


_STAGE_ORDER = {
    "normalization": 0,
    "validation": 1,
    "schema:raw": 2,
    "schema:cleaned": 3,
    "schema:validated": 4,
}


def _stage_sort_key(stage: str) -> tuple[int, str]:
    return (_STAGE_ORDER.get(stage, len(_STAGE_ORDER)), stage)


def _preferred_event(left: Finding, right: Finding) -> Finding:
    left_stage = min(left.stage_provenance or ("",), key=_stage_sort_key)
    right_stage = min(right.stage_provenance or ("",), key=_stage_sort_key)
    left_key = (_stage_sort_key(left_stage), left.message)
    right_key = (_stage_sort_key(right_stage), right.message)
    return left if left_key <= right_key else right


def canonicalize_findings(events: Sequence[Finding]) -> list[Finding]:
    """Merge repeated finding events without using message wording as identity.

    Domain findings merge across stages when their source, item, field, and rule
    agree. Schema findings additionally retain stage and schema-constraint identity
    so genuinely distinct contract failures are not collapsed.
    """

    merged: dict[tuple[str, ...], Finding] = {}
    for event in events:
        stages = tuple(sorted(set(event.stage_provenance), key=_stage_sort_key))
        normalized_event = replace(event, stage_provenance=stages)
        existing = merged.get(normalized_event.identity_key)
        if existing is None:
            merged[normalized_event.identity_key] = normalized_event
            continue

        preferred = _preferred_event(existing, normalized_event)
        severity = (
            "error"
            if "error" in {existing.severity, normalized_event.severity}
            else preferred.severity
        )
        merged[normalized_event.identity_key] = replace(
            preferred,
            severity=severity,
            stage_provenance=tuple(
                sorted(
                    set(existing.stage_provenance) | set(normalized_event.stage_provenance),
                    key=_stage_sort_key,
                )
            ),
            event_count=existing.event_count + normalized_event.event_count,
        )
    return list(merged.values())


@dataclass(frozen=True)
class TraceEntry:
    item_id: str
    source_locator: str
    input_row: int | None
    field: str
    original_value: Any
    normalized_value: Any
    transformation_rule_id: str
    validation_rule_ids: tuple[str, ...] = ()
    finding_ids: tuple[str, ...] = ()
    finding_event_provenance: tuple[str, ...] = ()
    finding: str = ""
    output_record_identity: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "item_id": self.item_id,
            "source_locator": self.source_locator,
            "input_row": self.input_row,
            "field": self.field,
            "original_value": self.original_value,
            "normalized_value": self.normalized_value,
            "transformation_rule_id": self.transformation_rule_id,
            "validation_rule_ids": list(self.validation_rule_ids),
            "finding_ids": list(self.finding_ids),
            "finding_event_provenance": list(self.finding_event_provenance),
            "finding": self.finding,
            "output_record_identity": self.output_record_identity,
        }


@dataclass
class CleaningResult:
    records: list[dict[str, Any]]
    findings: list[Finding]
    traceability: list[TraceEntry]


@dataclass
class ValidationResult:
    records: list[dict[str, Any]]
    findings: list[Finding]
    traceability: list[TraceEntry]

    @property
    def valid(self) -> bool:
        return not any(finding.severity == "error" for finding in self.findings)

    def single_response(self) -> dict[str, Any]:
        if len(self.records) != 1:
            raise ValueError("single_response requires exactly one record")
        return {
            "valid": self.valid,
            "record": self.records[0],
            "findings": [finding.as_dict() for finding in self.findings],
            "traceability": [entry.as_dict() for entry in self.traceability],
        }

    def batch_response(self) -> dict[str, Any]:
        return {
            "valid": self.valid,
            "records": self.records,
            "findings": [finding.as_dict() for finding in self.findings],
            "traceability": [entry.as_dict() for entry in self.traceability],
        }


@dataclass
class PipelineRunResult:
    result: str
    source_path: str
    source_sha256: str
    output_dir: str
    record_count: int
    valid_record_count: int
    invalid_record_count: int
    finding_count: int
    outputs: dict[str, dict[str, Any]] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "result": self.result,
            "source_path": self.source_path,
            "source_sha256": self.source_sha256,
            "output_dir": self.output_dir,
            "record_count": self.record_count,
            "valid_record_count": self.valid_record_count,
            "invalid_record_count": self.invalid_record_count,
            "finding_count": self.finding_count,
            "outputs": self.outputs,
        }
