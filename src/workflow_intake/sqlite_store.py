from __future__ import annotations

import csv
import hashlib
import json
import re
import sqlite3
from pathlib import Path
from typing import Any, cast

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_INPUT = ROOT / "data" / "processed" / "workflow_items_validated.csv"
DEFAULT_FINDINGS = ROOT / "data" / "processed" / "validation_findings.csv"
DEFAULT_TRACEABILITY = ROOT / "data" / "processed" / "transformation_traceability.csv"
DEFAULT_DATABASE = ROOT / "build" / "workflow_intake.sqlite"
DEFAULT_SQL_OUTPUT = ROOT / "reports" / "generated" / "sql"
DDL_PATH = ROOT / "sql" / "01_create_tables.sql"
QUERY_FILES = (
    ROOT / "sql" / "02_data_quality_checks.sql",
    ROOT / "sql" / "03_kpi_queries.sql",
    ROOT / "sql" / "04_gap_analysis_queries.sql",
)
QUERY_PATTERN = re.compile(r"^-- query: ([a-z0-9_]+)\s*$\n(.*?;)", re.MULTILINE | re.DOTALL)


def _nullable(value: str | None) -> str | None:
    cleaned = (value or "").strip()
    return cleaned or None


def _boolean_integer(value: str | None) -> int | None:
    cleaned = (value or "").strip().lower()
    if cleaned == "true":
        return 1
    if cleaned == "false":
        return 0
    return None


def _integer(value: str | None, *, default: int = 0) -> int:
    cleaned = (value or "").strip()
    return int(cleaned) if cleaned else default


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    return [cast(dict[str, str], {key: value or "" for key, value in row.items()}) for row in rows]


def _write_csv(path: Path, headers: list[str], rows: list[tuple[Any, ...]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(headers)
        writer.writerows(rows)


def _validate_database_target(path: Path) -> Path:
    resolved = path.resolve()
    if resolved.suffix.lower() != ".sqlite":
        raise ValueError(f"Generated database must use the .sqlite suffix: {resolved}")
    if resolved.parent == Path(resolved.anchor):
        raise ValueError(f"Generated database may not be written at a drive root: {resolved}")
    return resolved


def _replace_database_if_authorized(path: Path, *, replace_existing: bool) -> None:
    """Replace only the managed build database or an explicitly approved target."""

    if not path.exists():
        return
    managed_root = (ROOT / "build").resolve()
    inside_managed_root = path == managed_root or managed_root in path.parents
    if not inside_managed_root and not replace_existing:
        raise FileExistsError(
            "Refusing to replace an existing database outside the managed build directory; "
            "pass replace_existing=True (CLI: --replace-existing) for the exact target"
        )
    path.unlink()


def _locator_rows(
    records: list[dict[str, str]], traceability: list[dict[str, str]]
) -> list[tuple[str, int | None]]:
    explicit = [row.get("source_locator", "").strip() for row in records]
    if explicit and all(explicit):
        if len(set(explicit)) != len(explicit):
            raise ValueError("Validated records must have unique source_locator values")
        input_rows: dict[str, int | None] = {}
        for trace in traceability:
            locator = trace.get("source_locator", "").strip()
            if locator and locator not in input_rows:
                value = trace.get("input_row", "").strip()
                input_rows[locator] = int(value) if value else None
        return [(locator, input_rows.get(locator)) for locator in explicit]

    by_locator: dict[str, int | None] = {}
    for trace in traceability:
        locator = trace.get("source_locator", "").strip()
        if not locator:
            continue
        value = trace.get("input_row", "").strip()
        input_row = int(value) if value else None
        previous = by_locator.setdefault(locator, input_row)
        if previous != input_row:
            raise ValueError(f"Traceability has conflicting input rows for {locator}")
    ordered = sorted(
        by_locator.items(),
        key=lambda item: (item[1] is None, item[1] if item[1] is not None else 0, item[0]),
    )
    if len(ordered) != len(records):
        raise ValueError("Could not reconcile one stable source locator per validated record")
    return ordered


def _finding_class(row: dict[str, str]) -> str:
    explicit = row.get("finding_class", "").strip()
    if explicit:
        return explicit
    return "schema" if row.get("rule_id", "").startswith("SCHEMA-") else "domain"


def build_database(
    input_path: Path = DEFAULT_INPUT,
    findings_path: Path = DEFAULT_FINDINGS,
    traceability_path: Path = DEFAULT_TRACEABILITY,
    database_path: Path = DEFAULT_DATABASE,
    *,
    replace_existing: bool = False,
) -> dict[str, Any]:
    """Build valid and review SQLite surfaces without discarding invalid intake rows."""

    database_path = _validate_database_target(database_path)
    database_path.parent.mkdir(parents=True, exist_ok=True)
    _replace_database_if_authorized(database_path, replace_existing=replace_existing)
    records = _read_csv(input_path)
    findings = _read_csv(findings_path) if findings_path.exists() else []
    traceability = _read_csv(traceability_path) if traceability_path.exists() else []
    locator_rows = _locator_rows(records, traceability)
    record_locators = [locator for locator, _ in locator_rows]
    if len(set(record_locators)) != len(records):
        raise ValueError("Each intake record must retain a unique source locator")

    item_targets: dict[str, list[str]] = {}
    for row, (locator, _) in zip(records, locator_rows, strict=True):
        item_id = row.get("item_id", "").strip()
        if item_id:
            item_targets.setdefault(item_id, []).append(locator)

    connection = sqlite3.connect(database_path)
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.executescript(DDL_PATH.read_text(encoding="utf-8"))
        connection.execute("BEGIN")
        for row, (locator, input_row) in zip(records, locator_rows, strict=True):
            issue_count = _integer(row.get("validation_issue_count"))
            validation_status = row.get("validation_status", "Invalid") or "Invalid"
            human_review_status = row.get("human_review_status", "Required") or "Required"
            disposition = "Valid" if validation_status == "Valid" else "ReviewRequired"
            valid_state_is_incoherent = human_review_status != "NotRequired" or issue_count != 0
            if disposition == "Valid" and valid_state_is_incoherent:
                raise ValueError(f"Incoherent valid state at {locator}")
            if disposition == "ReviewRequired" and (
                human_review_status != "Required" or issue_count < 1
            ):
                raise ValueError(f"Incoherent review state at {locator}")

            connection.execute(
                """
                INSERT INTO workflow_intake_staging (
                    source_locator, input_row, item_id, source, submitted_date,
                    request_type, description, reported_priority, normalized_priority,
                    assigned_team, status, resolution_notes, customer_impact,
                    system_area, duplicate_of, missing_info_flag, validation_status,
                    human_review_status, validation_issue_count, validation_issues,
                    disposition, record_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    locator,
                    input_row,
                    row.get("item_id", ""),
                    row.get("source", ""),
                    row.get("submitted_date", ""),
                    row.get("request_type", ""),
                    row.get("description", ""),
                    row.get("reported_priority", ""),
                    row.get("normalized_priority", ""),
                    _nullable(row.get("assigned_team")),
                    row.get("status", ""),
                    _nullable(row.get("resolution_notes")),
                    row.get("customer_impact", ""),
                    row.get("system_area", ""),
                    _nullable(row.get("duplicate_of")),
                    _boolean_integer(row.get("missing_info_flag")),
                    validation_status,
                    human_review_status,
                    issue_count,
                    row.get("validation_issues", ""),
                    disposition,
                    json.dumps(row, sort_keys=True, separators=(",", ":")),
                ),
            )

        for row, (locator, _) in zip(records, locator_rows, strict=True):
            if row.get("validation_status") != "Valid":
                continue
            duplicate_of = _nullable(row.get("duplicate_of"))
            target_candidates = item_targets.get(duplicate_of or "", [])
            target_locator = target_candidates[0] if len(target_candidates) == 1 else None
            connection.execute(
                """
                INSERT INTO workflow_items_valid (
                    source_locator, item_id, source, submitted_date, request_type,
                    description, reported_priority, normalized_priority, assigned_team,
                    status, resolution_notes, customer_impact, system_area, duplicate_of,
                    duplicate_of_source_locator, missing_info_flag, validation_status,
                    human_review_status, validation_issue_count
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    locator,
                    row["item_id"],
                    row["source"],
                    row["submitted_date"],
                    row["request_type"],
                    row["description"],
                    row["reported_priority"],
                    row["normalized_priority"],
                    _nullable(row.get("assigned_team")),
                    row["status"],
                    _nullable(row.get("resolution_notes")),
                    row["customer_impact"],
                    row["system_area"],
                    duplicate_of,
                    target_locator,
                    _boolean_integer(row.get("missing_info_flag")),
                    row["validation_status"],
                    row["human_review_status"],
                    _integer(row.get("validation_issue_count")),
                ),
            )

        for index, finding in enumerate(findings, start=1):
            locator = finding.get("source_locator", "").strip()
            connection.execute(
                """
                INSERT INTO validation_findings (
                    finding_id, source_locator, item_id, rule_id, field_name, severity,
                    finding_class, stage_provenance, event_count, constraint_id,
                    message, original_value, normalized_value
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    finding.get("finding_id") or f"FIND-{index:04d}",
                    locator,
                    finding.get("item_id", ""),
                    finding["rule_id"],
                    _nullable(finding.get("field_name") or finding.get("field")),
                    finding.get("severity", "error"),
                    _finding_class(finding),
                    finding.get("stage_provenance", ""),
                    _integer(finding.get("event_count"), default=1),
                    _nullable(finding.get("constraint_id")),
                    finding["message"],
                    finding.get("original_value", ""),
                    finding.get("normalized_value", ""),
                ),
            )

        for index, trace in enumerate(traceability, start=1):
            connection.execute(
                """
                INSERT INTO transformation_traceability (
                    trace_id, source_locator, item_id, input_row, field_name,
                    original_value, normalized_value, transformation_rule_id,
                    validation_rule_ids, finding_ids, finding_event_provenance,
                    finding, output_record_identity
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    f"TRACE-{index:06d}",
                    trace["source_locator"],
                    trace.get("item_id", ""),
                    _integer(trace.get("input_row"), default=0) or None,
                    trace.get("field", ""),
                    trace.get("original_value", ""),
                    trace.get("normalized_value", ""),
                    trace.get("transformation_rule_id", ""),
                    trace.get("validation_rule_ids", ""),
                    trace.get("finding_ids", ""),
                    trace.get("finding_event_provenance", ""),
                    trace.get("finding", ""),
                    trace.get("output_record_identity", ""),
                ),
            )
        connection.commit()

        foreign_key_errors = list(connection.execute("PRAGMA foreign_key_check"))
        integrity_result = connection.execute("PRAGMA integrity_check").fetchone()[0]
        intake_count = connection.execute(
            "SELECT COUNT(*) FROM workflow_intake_staging"
        ).fetchone()[0]
        valid_count = connection.execute("SELECT COUNT(*) FROM workflow_items_valid").fetchone()[0]
        review_count = connection.execute(
            "SELECT COUNT(*) FROM workflow_intake_staging WHERE disposition = 'ReviewRequired'"
        ).fetchone()[0]
        finding_count = connection.execute("SELECT COUNT(*) FROM validation_findings").fetchone()[0]
        traceability_count = connection.execute(
            "SELECT COUNT(*) FROM transformation_traceability"
        ).fetchone()[0]
        issue_reconciliation_errors = connection.execute(
            """
            SELECT COUNT(*) FROM (
                SELECT s.source_locator
                FROM workflow_intake_staging AS s
                LEFT JOIN validation_findings AS f
                    ON f.source_locator = s.source_locator
                GROUP BY s.source_locator, s.validation_issue_count, s.disposition
                HAVING COUNT(f.finding_id) <> s.validation_issue_count
                    OR (s.disposition = 'Valid' AND COUNT(f.finding_id) <> 0)
            )
            """
        ).fetchone()[0]
        missing_traceability_count = connection.execute(
            """
            SELECT COUNT(*) FROM workflow_intake_staging AS s
            WHERE NOT EXISTS (
                SELECT 1 FROM transformation_traceability AS t
                WHERE t.source_locator = s.source_locator
            )
            """
        ).fetchone()[0]
        if (
            foreign_key_errors
            or integrity_result != "ok"
            or intake_count != len(records)
            or valid_count + review_count != intake_count
            or finding_count != len(findings)
            or traceability_count != len(traceability)
            or issue_reconciliation_errors != 0
            or missing_traceability_count != 0
        ):
            raise RuntimeError("SQLite valid/review reconciliation failed")
    finally:
        connection.close()

    return {
        "result": "PASS",
        "database_path": str(database_path),
        "input_path": str(input_path.resolve()),
        "input_sha256": _sha256(input_path),
        "record_count": len(records),
        "intake_record_count": len(records),
        "valid_record_count": valid_count,
        "review_required_record_count": review_count,
        "finding_count": len(findings),
        "traceability_row_count": len(traceability),
        "issue_reconciliation_error_count": 0,
        "missing_traceability_record_count": 0,
        "foreign_key_error_count": 0,
        "integrity_check": "ok",
    }


def _named_queries(path: Path) -> list[tuple[str, str]]:
    text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    queries = [(match.group(1), match.group(2)) for match in QUERY_PATTERN.finditer(text)]
    if not queries:
        raise ValueError(f"No named queries found in {path}")
    return queries


def export_sql_results(
    database_path: Path = DEFAULT_DATABASE,
    output_dir: Path = DEFAULT_SQL_OUTPUT,
) -> dict[str, Any]:
    """Execute every named SQL query and export deterministic CSV results."""

    output_dir.mkdir(parents=True, exist_ok=True)
    outputs: list[dict[str, Any]] = []
    connection = sqlite3.connect(database_path)
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        for query_file in QUERY_FILES:
            for name, query in _named_queries(query_file):
                cursor = connection.execute(query)
                headers = [description[0] for description in cursor.description]
                rows = cursor.fetchall()
                output_path = output_dir / f"{name}.csv"
                _write_csv(output_path, headers, rows)
                outputs.append(
                    {
                        "query": name,
                        "source_sql": str(query_file.relative_to(ROOT)),
                        "row_count": len(rows),
                        "output_path": str(output_path),
                        "sha256": _sha256(output_path),
                    }
                )
    finally:
        connection.close()

    return {"result": "PASS", "query_count": len(outputs), "outputs": outputs}
