from __future__ import annotations

import csv
import hashlib
import sqlite3
from pathlib import Path

from workflow_intake.pipeline import run_pipeline
from workflow_intake.reporting import REPORT_PATHS, generate_reports
from workflow_intake.sqlite_store import (
    DEFAULT_DATABASE,
    DEFAULT_SQL_OUTPUT,
    QUERY_FILES,
    _named_queries,
    build_database,
    export_sql_results,
)

ROOT = Path(__file__).resolve().parents[1]


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def test_sqlite_build_enforces_relationships_and_loads_generated_truth() -> None:
    run_pipeline()
    result = build_database()

    assert result["result"] == "PASS"
    assert result["record_count"] == 30
    assert result["foreign_key_error_count"] == 0
    assert result["integrity_check"] == "ok"

    connection = sqlite3.connect(DEFAULT_DATABASE)
    try:
        assert connection.execute("PRAGMA foreign_keys").fetchone() == (0,)
        assert connection.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert connection.execute("SELECT COUNT(*) FROM workflow_items").fetchone() == (30,)
        duplicate_count = connection.execute(
            "SELECT COUNT(*) FROM workflow_items WHERE duplicate_of IS NOT NULL"
        ).fetchone()[0]
        assert duplicate_count == 3
    finally:
        connection.close()


def test_every_named_sql_query_executes_and_exports_stable_csv() -> None:
    run_pipeline()
    build_database()
    first = export_sql_results()
    first_hashes = {output["query"]: output["sha256"] for output in first["outputs"]}
    second = export_sql_results()
    second_hashes = {output["query"]: output["sha256"] for output in second["outputs"]}

    expected_query_count = sum(len(_named_queries(path)) for path in QUERY_FILES)
    assert first["result"] == "PASS"
    assert first["query_count"] == expected_query_count
    assert first_hashes == second_hashes
    assert all(path.exists() for path in DEFAULT_SQL_OUTPUT.glob("*.csv"))


def test_generated_reports_reconcile_and_are_byte_deterministic() -> None:
    run_pipeline()
    build_database()
    export_sql_results()
    first = generate_reports()
    hashes = {
        name: hashlib.sha256(path.read_bytes()).hexdigest() for name, path in REPORT_PATHS.items()
    }
    second = generate_reports()

    assert first["result"] == "PASS"
    assert first["reconciliation"]["result"] == "PASS"
    assert second == first
    assert hashes == {
        name: hashlib.sha256(path.read_bytes()).hexdigest() for name, path in REPORT_PATHS.items()
    }
    assert len(_rows(DEFAULT_SQL_OUTPUT / "summary_metrics.csv")) == 1


def test_committed_representative_report_is_current() -> None:
    representative = ROOT / "reports" / "sample_summary.md"
    before = representative.read_bytes()
    run_pipeline()
    build_database()
    export_sql_results()
    generate_reports()

    assert REPORT_PATHS["stakeholder"].read_bytes() == before


def test_header_only_is_a_zero_row_report_with_a_review_note(tmp_path: Path) -> None:
    source = ROOT / "data/raw/workflow_intake_sample.csv"
    sample = tmp_path / "empty.csv"
    header = source.read_text(encoding="utf-8-sig").splitlines()[0]
    sample.write_text(header + "\n", encoding="utf-8")
    outputs = run_pipeline(sample, tmp_path / "clean")["outputs"]
    validated = Path(outputs["validated_csv"]["path"])
    findings = Path(outputs["findings_csv"]["path"])
    trace = Path(outputs["traceability_csv"]["path"])
    db = tmp_path / "test.sqlite"
    sql = tmp_path / "sql"
    build_database(
        input_path=validated, findings_path=findings, traceability_path=trace, database_path=db
    )
    export_sql_results(database_path=db, output_dir=sql)
    for name in ("summary_metrics", "closure_documentation"):
        (summary,) = _rows(sql / f"{name}.csv")
        assert all(v == "0" for k, v in summary.items() if k != "metric_scope")
    reports = tmp_path / "reports"
    result = generate_reports(
        validated_path=validated,
        findings_path=findings,
        traceability_path=trace,
        sql_output_dir=sql,
        report_dir=reports,
    )
    assert result["reconciliation"]["result"] == "PASS"
    assert "Confirm the input period" in (reports / "stakeholder_summary.md").read_text()
