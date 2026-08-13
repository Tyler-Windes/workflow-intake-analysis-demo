from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from .models import (
    CLEANED_FIELDS,
    RAW_FIELDS,
    VALIDATED_FIELDS,
    Finding,
    PipelineRunResult,
    TraceEntry,
    canonicalize_findings,
)
from .normalization import normalize_records
from .traceability import enrich_traceability
from .validation import schema_findings, validate_records

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_INPUT = ROOT / "data" / "raw" / "workflow_intake_sample.csv"
DEFAULT_OUTPUT = ROOT / "data" / "processed"
FINDING_FIELDS = (
    "finding_id",
    "item_id",
    "rule_id",
    "field",
    "severity",
    "finding_class",
    "stage_provenance",
    "event_count",
    "constraint_id",
    "message",
    "source_locator",
    "original_value",
    "normalized_value",
)
TRACE_FIELDS = (
    "item_id",
    "source_locator",
    "input_row",
    "field",
    "original_value",
    "normalized_value",
    "transformation_rule_id",
    "validation_rule_ids",
    "finding_ids",
    "finding_event_provenance",
    "finding",
    "output_record_identity",
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def _resolve_boundary_path(path: Path) -> Path:
    """Resolve absolute inputs directly and repository-relative inputs from ROOT."""

    if path.drive and not path.is_absolute():
        raise ValueError(f"Drive-relative paths are not supported: {path}")
    return path.resolve() if path.is_absolute() else (ROOT / path).resolve()


def _reported_path(path: Path) -> str:
    """Render project paths portably and external paths as safe absolute paths."""

    resolved = path.resolve()
    root = ROOT.resolve()
    try:
        relative = resolved.relative_to(root)
    except ValueError:
        return str(resolved)
    return relative.as_posix() or "."


def _csv_value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, list):
        return " | ".join(str(item) for item in value)
    return str(value)


def _write_csv(path: Path, fieldnames: Sequence[str], rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({field: _csv_value(row.get(field)) for field in fieldnames})


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def _raw_schema_findings(
    records: Sequence[Mapping[str, Any]], locators: Sequence[str]
) -> list[Finding]:
    findings: list[Finding] = []
    for record, locator in zip(records, locators, strict=True):
        findings.extend(
            schema_findings(
                record,
                schema_name="raw_workflow_item.schema.json",
                source_locator=locator,
                rule_id="SCHEMA-RAW",
                stage="schema:raw",
            )
        )
    return findings


def _result_for_records(
    raw_records: Sequence[Mapping[str, Any]],
    *,
    locators: Sequence[str],
    input_rows: Sequence[int | None],
) -> tuple[list[dict[str, Any]], list[Finding], list[TraceEntry]]:
    cleaning = normalize_records(raw_records, source_locators=locators, input_rows=input_rows)
    findings = _raw_schema_findings(raw_records, locators)
    findings.extend(cleaning.findings)
    findings.extend(validate_records(cleaning.records, source_locators=locators))
    for record, locator in zip(cleaning.records, locators, strict=True):
        findings.extend(
            schema_findings(
                record,
                schema_name="cleaned_workflow_item.schema.json",
                source_locator=locator,
                rule_id="SCHEMA-CLEANED",
                stage="schema:cleaned",
            )
        )

    canonical_findings = canonicalize_findings(findings)
    traceability = enrich_traceability(cleaning.traceability, canonical_findings)
    return cleaning.records, canonical_findings, traceability


def _validated_records(
    cleaned: list[dict[str, Any]], findings: list[Finding], locators: Sequence[str]
) -> list[dict[str, Any]]:
    by_locator: dict[str, list[Finding]] = {}
    for finding in findings:
        by_locator.setdefault(finding.source_locator, []).append(finding)

    output: list[dict[str, Any]] = []
    for record, locator in zip(cleaned, locators, strict=True):
        record_findings = by_locator.get(locator, [])
        issues = [
            f"{finding.rule_id} [{finding.finding_id}]: {finding.message}"
            for finding in record_findings
        ]
        output.append(
            {
                "source_locator": locator,
                **record,
                "human_review_status": "Required" if issues else "NotRequired",
                "validation_status": "Invalid" if issues else "Valid",
                "validation_issue_count": len(record_findings),
                "validation_issues": issues,
            }
        )
    return output


def _assert_validated_contract(
    records: Sequence[Mapping[str, Any]], locators: Sequence[str]
) -> None:
    contract_findings: list[Finding] = []
    for record, locator in zip(records, locators, strict=True):
        issue_count = record.get("validation_issue_count")
        issues = record.get("validation_issues")
        if (
            not isinstance(issue_count, int)
            or isinstance(issue_count, bool)
            or not isinstance(issues, list)
            or issue_count != len(issues)
        ):
            raise RuntimeError(
                "Generated validated finding summary is inconsistent: "
                f"{locator}:validation_issue_count={issue_count!r}:"
                f"validation_issues={issues!r}"
            )
        contract_findings.extend(
            schema_findings(
                record,
                schema_name="validated_workflow_item.schema.json",
                source_locator=locator,
                rule_id="SCHEMA-VALIDATED",
                stage="schema:validated",
            )
        )
    if contract_findings:
        details = "; ".join(
            f"{finding.source_locator}:{finding.field}:{finding.message}"
            for finding in contract_findings
        )
        raise RuntimeError(f"Generated validated contract failed: {details}")


def validate_workflow_item(
    record: Mapping[str, Any], *, source_locator: str = "api:request"
) -> dict[str, Any]:
    cleaned, findings, traceability = _result_for_records(
        [record], locators=[source_locator], input_rows=[None]
    )
    validated = _validated_records(cleaned, findings, [source_locator])
    _assert_validated_contract(validated, [source_locator])
    return {
        "valid": not findings,
        "record": validated[0],
        "findings": [finding.as_dict() for finding in findings],
        "traceability": [entry.as_dict() for entry in traceability],
    }


def validate_workflow_batch(
    records: Sequence[Mapping[str, Any]], *, source_prefix: str = "api:batch"
) -> dict[str, Any]:
    locators = [f"{source_prefix}:{index}" for index in range(1, len(records) + 1)]
    cleaned, findings, traceability = _result_for_records(
        records, locators=locators, input_rows=[None] * len(records)
    )
    validated = _validated_records(cleaned, findings, locators)
    _assert_validated_contract(validated, locators)
    return {
        "valid": not findings,
        "records": validated,
        "findings": [finding.as_dict() for finding in findings],
        "traceability": [entry.as_dict() for entry in traceability],
    }


def _finding_rows(findings: list[Finding]) -> list[dict[str, Any]]:
    return [finding.as_dict() for finding in findings]


def run_pipeline(
    input_path: Path = DEFAULT_INPUT, output_dir: Path = DEFAULT_OUTPUT
) -> dict[str, Any]:
    input_path = _resolve_boundary_path(input_path)
    output_dir = _resolve_boundary_path(output_dir)
    before_hash = _sha256(input_path)
    with input_path.open("r", newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != RAW_FIELDS:
            raise ValueError("Raw CSV header does not match the controlled intake contract")
        raw_records = list(reader)

    locators = [f"csv:row:{row}" for row in range(2, len(raw_records) + 2)]
    input_rows = list(range(2, len(raw_records) + 2))
    cleaned, findings, traceability = _result_for_records(
        raw_records, locators=locators, input_rows=input_rows
    )
    validated = _validated_records(cleaned, findings, locators)
    _assert_validated_contract(validated, locators)

    output_paths = {
        "cleaned_csv": output_dir / "workflow_items_clean.csv",
        "validated_csv": output_dir / "workflow_items_validated.csv",
        "findings_csv": output_dir / "validation_findings.csv",
        "traceability_csv": output_dir / "transformation_traceability.csv",
        "traceability_json": output_dir / "transformation_traceability.json",
    }
    _write_csv(output_paths["cleaned_csv"], CLEANED_FIELDS, cleaned)
    _write_csv(output_paths["validated_csv"], VALIDATED_FIELDS, validated)
    _write_csv(output_paths["findings_csv"], FINDING_FIELDS, _finding_rows(findings))
    _write_csv(
        output_paths["traceability_csv"],
        TRACE_FIELDS,
        [entry.as_dict() for entry in traceability],
    )
    _write_json(
        output_paths["traceability_json"],
        [entry.as_dict() for entry in traceability],
    )

    if _sha256(input_path) != before_hash:
        raise RuntimeError("Raw input changed during the pipeline run")
    valid_count = sum(record["validation_status"] == "Valid" for record in validated)
    result = PipelineRunResult(
        result="PASS_WITH_FINDINGS" if findings else "PASS",
        source_path=_reported_path(input_path),
        source_sha256=before_hash,
        output_dir=_reported_path(output_dir),
        record_count=len(validated),
        valid_record_count=valid_count,
        invalid_record_count=len(validated) - valid_count,
        finding_count=len(findings),
        outputs={
            name: {
                "path": _reported_path(path),
                "bytes": path.stat().st_size,
                "sha256": _sha256(path),
            }
            for name, path in output_paths.items()
        },
    )
    return result.as_dict()


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the deterministic workflow-intake pipeline")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    print(json.dumps(run_pipeline(args.input, args.output_dir), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
