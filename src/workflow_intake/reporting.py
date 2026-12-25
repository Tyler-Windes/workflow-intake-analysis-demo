from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path
from typing import Any, cast

from workflow_intake.sqlite_store import DEFAULT_SQL_OUTPUT, ROOT

VALIDATED_PATH = ROOT / "data" / "processed" / "workflow_items_validated.csv"
FINDINGS_PATH = ROOT / "data" / "processed" / "validation_findings.csv"
TRACEABILITY_PATH = ROOT / "data" / "processed" / "transformation_traceability.csv"
REPORT_DIR = ROOT / "reports" / "generated"


def _report_paths(report_dir: Path) -> dict[str, Path]:
    return {
        "data_quality": report_dir / "data_quality_findings.md",
        "kpi": report_dir / "kpi_results.md",
        "sql": report_dir / "sql_result_summary.md",
        "transformation": report_dir / "transformation_summary.md",
        "reconciliation": report_dir / "reconciliation_summary.md",
        "stakeholder": report_dir / "stakeholder_summary.md",
    }


REPORT_PATHS = _report_paths(REPORT_DIR)


def _resolve_boundary_path(path: Path) -> Path:
    """Resolve repository-relative paths from ROOT and preserve absolute paths."""

    if path.drive and not path.is_absolute():
        raise ValueError(f"Drive-relative paths are not supported: {path}")
    return path.resolve() if path.is_absolute() else (ROOT / path).resolve()


def _reported_path(path: Path) -> str:
    """Report repository paths portably and external paths as safe absolute paths."""

    resolved = path.resolve()
    try:
        relative = resolved.relative_to(ROOT.resolve())
    except ValueError:
        return str(resolved)
    return relative.as_posix() or "."


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    return [cast(dict[str, str], {key: value or "" for key, value in row.items()}) for row in rows]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.rstrip() + "\n", encoding="utf-8", newline="\n")


def _metric_row(sql_output_dir: Path) -> dict[str, str]:
    rows = _read_csv(sql_output_dir / "summary_metrics.csv")
    if len(rows) != 1:
        raise RuntimeError("summary_metrics.csv must contain exactly one data row")
    return rows[0]


def _integer(row: dict[str, str], name: str) -> int:
    value = row.get(name)
    if value is None or not value.isdigit():
        raise RuntimeError(f"Expected a non-negative integer in {name}: {value!r}")
    return int(value)


def _issue_entries(row: dict[str, str]) -> list[str]:
    return [entry for entry in row.get("validation_issues", "").split(" | ") if entry]


def reconcile_generated_outputs(
    *,
    validated_path: Path = VALIDATED_PATH,
    findings_path: Path = FINDINGS_PATH,
    traceability_path: Path = TRACEABILITY_PATH,
    sql_output_dir: Path = DEFAULT_SQL_OUTPUT,
) -> dict[str, Any]:
    validated_path = _resolve_boundary_path(validated_path)
    findings_path = _resolve_boundary_path(findings_path)
    traceability_path = _resolve_boundary_path(traceability_path)
    sql_output_dir = _resolve_boundary_path(sql_output_dir)
    records = _read_csv(validated_path)
    findings = _read_csv(findings_path)
    traceability = _read_csv(traceability_path)
    metrics = _metric_row(sql_output_dir)
    sql_invalid = _read_csv(sql_output_dir / "invalid_records.csv")
    sql_findings = _read_csv(sql_output_dir / "finding_counts.csv")

    record_locators = {row["source_locator"] for row in records}
    finding_locators = {row["source_locator"] for row in findings}
    trace_locators = {row["source_locator"] for row in traceability}
    valid_records = [row for row in records if row["validation_status"] == "Valid"]
    review_records = [row for row in records if row["validation_status"] == "Invalid"]
    event_count = sum(int(row.get("event_count") or "1") for row in findings)
    issue_count = sum(int(row["validation_issue_count"]) for row in records)

    state_consistent = all(
        (
            row["validation_status"] == "Valid"
            and row["human_review_status"] == "NotRequired"
            and int(row["validation_issue_count"]) == 0
            and not _issue_entries(row)
        )
        or (
            row["validation_status"] == "Invalid"
            and row["human_review_status"] == "Required"
            and int(row["validation_issue_count"]) >= 1
            and int(row["validation_issue_count"]) == len(_issue_entries(row))
        )
        for row in records
    )
    checks = {
        "validated_record_count_matches_all_intake_sql": len(records)
        == _integer(metrics, "total_intake_records"),
        "valid_plus_review_equals_all_intake": len(valid_records) + len(review_records)
        == len(records),
        "valid_record_count_matches_sql": len(valid_records) == _integer(metrics, "valid_records"),
        "review_record_count_matches_sql": len(review_records)
        == _integer(metrics, "review_required_records"),
        "review_detail_count_matches_sql": len(sql_invalid) == len(review_records),
        "canonical_finding_count_matches_sql": sum(
            int(row["canonical_finding_count"]) for row in sql_findings
        )
        == len(findings),
        "finding_event_count_matches_sql": sum(
            int(row["finding_event_count"]) for row in sql_findings
        )
        == event_count,
        "record_issue_count_matches_canonical_findings": issue_count == len(findings),
        "validated_state_summaries_are_coherent": state_consistent,
        "every_record_has_traceability": record_locators <= trace_locators,
        "no_traceability_for_unknown_record": trace_locators <= record_locators,
        "no_finding_for_unknown_record": finding_locators <= record_locators,
    }
    failed = [name for name, passed in checks.items() if not passed]
    if failed:
        raise RuntimeError(f"Generated-output reconciliation failed: {', '.join(failed)}")

    numeric_names = (
        "total_records",
        "total_intake_records",
        "valid_records",
        "invalid_records",
        "review_required_records",
        "duplicate_references",
        "unresolved_high_impact_records",
        "canonical_findings",
        "finding_events",
    )
    return {
        "result": "PASS",
        "checks": checks,
        "record_count": len(records),
        "valid_record_count": len(valid_records),
        "review_required_record_count": len(review_records),
        "finding_count": len(findings),
        "finding_event_count": event_count,
        "traceability_row_count": len(traceability),
        "metrics": {name: _integer(metrics, name) for name in numeric_names},
        "metric_scope": metrics.get("metric_scope", ""),
    }


def generate_reports(
    *,
    validated_path: Path = VALIDATED_PATH,
    findings_path: Path = FINDINGS_PATH,
    traceability_path: Path = TRACEABILITY_PATH,
    sql_output_dir: Path = DEFAULT_SQL_OUTPUT,
    report_dir: Path = REPORT_DIR,
) -> dict[str, Any]:
    validated_path = _resolve_boundary_path(validated_path)
    findings_path = _resolve_boundary_path(findings_path)
    traceability_path = _resolve_boundary_path(traceability_path)
    sql_output_dir = _resolve_boundary_path(sql_output_dir)
    report_dir = _resolve_boundary_path(report_dir)
    report_paths = _report_paths(report_dir)
    reconciliation = reconcile_generated_outputs(
        validated_path=validated_path,
        findings_path=findings_path,
        traceability_path=traceability_path,
        sql_output_dir=sql_output_dir,
    )
    metrics = reconciliation["metrics"]
    findings = _read_csv(findings_path)
    traceability = _read_csv(traceability_path)
    sql_files = sorted(sql_output_dir.glob("*.csv"), key=lambda path: path.name)

    finding_counts: dict[tuple[str, str, str], tuple[int, int]] = {}
    for finding in findings:
        key = (
            finding["rule_id"],
            finding.get("finding_class", "domain"),
            finding.get("severity", "error"),
        )
        canonical, events = finding_counts.get(key, (0, 0))
        finding_counts[key] = (canonical + 1, events + int(finding.get("event_count") or "1"))
    finding_lines = [
        f"| {rule_id} | {finding_class} | {severity} | {canonical} | {events} |"
        for (rule_id, finding_class, severity), (canonical, events) in sorted(
            finding_counts.items()
        )
    ] or ["| None | None | None | 0 | 0 |"]

    _write_text(
        report_paths["data_quality"],
        """# Generated Data-Quality Findings

## Observed result

| Rule | Class | Severity | Canonical findings | Stage events |
|---|---|---|---:|---:|
"""
        + "\n".join(finding_lines)
        + f"""

Canonical findings: **{reconciliation["finding_count"]}**; observed stage events:
**{reconciliation["finding_event_count"]}** across **{metrics["review_required_records"]}**
review-required records. Domain findings are counted once by stable identity while stage
provenance remains retained.

## Interpretation

The all-intake finding surface identifies synthetic records requiring correction or human review.

## Recommendation

Review each canonical finding with its stage provenance and traceability before disposition.

""",
    )

    _write_text(
        report_paths["kpi"],
        f"""# Generated KPI Results

## Observed result

| Metric | Scope | Count |
|---|---|---:|
| Total intake records | All intake | {metrics["total_intake_records"]} |
| Valid constrained records | Valid only | {metrics["valid_records"]} |
| Review-required records | Review only | {metrics["review_required_records"]} |
| Canonical findings | All intake | {metrics["canonical_findings"]} |
| Finding stage events | All intake | {metrics["finding_events"]} |
| Duplicate references | All intake | {metrics["duplicate_references"]} |
| Unresolved high-impact records | All intake | {metrics["unresolved_high_impact_records"]} |

## Interpretation

The split prevents review-required input from being mistaken for constrained valid truth.

## Recommendation

Use valid-only metrics for decision-ready analysis and review-only exports for remediation.

""",
    )

    sql_lines = [
        f"| `{path.name}` | {len(_read_csv(path))} | `{_sha256(path)}` |" for path in sql_files
    ]
    _write_text(
        report_paths["sql"],
        """# Generated SQL Result Summary

## Observed result

| Export | Data rows | SHA-256 |
|---|---:|---|
"""
        + "\n".join(sql_lines)
        + """

Every named query executed against the generated SQLite valid/review architecture.
Each export labels its all-intake, valid-only, or review-required scope.
""",
    )

    rule_counts: dict[str, int] = {}
    provenance_links = 0
    for row in traceability:
        rule_id = row["transformation_rule_id"]
        rule_counts[rule_id] = rule_counts.get(rule_id, 0) + 1
        provenance_links += len(
            [entry for entry in row.get("finding_event_provenance", "").split(" | ") if entry]
        )
    transformation_lines = [
        f"| {rule_id} | {count} |" for rule_id, count in sorted(rule_counts.items())
    ]
    _write_text(
        report_paths["transformation"],
        """# Generated Transformation Summary

## Observed result

| Transformation rule | Traceability rows |
|---|---:|
"""
        + "\n".join(transformation_lines)
        + f"""

Total traceability rows: **{len(traceability)}**. Finding-stage provenance links:
**{provenance_links}**.

""",
    )

    check_lines = [
        f"| {name} | {'PASS' if passed else 'FAIL'} |"
        for name, passed in reconciliation["checks"].items()
    ]
    _write_text(
        report_paths["reconciliation"],
        """# Generated Reconciliation Summary

## Observed result

| Check | Result |
|---|---|
"""
        + "\n".join(check_lines)
        + f"""

Overall result: **{reconciliation["result"]}**. All intake records remain represented as either
valid constrained records or review-required records.
""",
    )

    if metrics["total_intake_records"] == 0:
        _write_text(
            report_paths["stakeholder"],
            "# Generated Stakeholder Summary\n\n"
            "No requests were supplied for this run. "
            "Confirm the input period before using these totals.",
        )
    else:
        _write_text(
            report_paths["stakeholder"],
            f"""# Generated Stakeholder Summary

## Observed result

The local demonstrator processed **{metrics["total_intake_records"]}** fictional intake records.
**{metrics["valid_records"]}** entered the constrained valid surface and
**{metrics["review_required_records"]}** remained in the review surface. The project retained
**{metrics["canonical_findings"]}** canonical findings and **{metrics["finding_events"]}** stage
events without discarding invalid records.

## Interpretation

The valid/review split keeps exceptions queryable without weakening final-record constraints.

## Recommendation

Use findings and traceability to resolve review records before treating them as decision-ready.

""",
        )

    outputs = [
        {
            "path": _reported_path(path),
            "bytes": path.stat().st_size,
            "sha256": _sha256(path),
        }
        for path in report_paths.values()
    ]
    return {"result": "PASS", "reconciliation": reconciliation, "outputs": outputs}


def result_json(**kwargs: Any) -> str:
    return json.dumps(generate_reports(**kwargs), indent=2, sort_keys=True) + "\n"
