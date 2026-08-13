from __future__ import annotations

import csv
import hashlib
import sqlite3
from pathlib import Path

import pytest

from workflow_intake.pipeline import run_pipeline
from workflow_intake.reporting import generate_reports
from workflow_intake.sqlite_store import build_database, export_sql_results

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "fixtures" / "workflow_adversarial.csv"


def _hashes(root: Path) -> dict[str, str]:
    return {
        str(path.relative_to(root)).replace("\\", "/"): hashlib.sha256(
            path.read_bytes()
        ).hexdigest()
        for path in sorted(root.rglob("*"))
        if path.is_file() and path.suffix != ".sqlite"
    }


def _run_complete(output_root: Path) -> dict[str, object]:
    processed = output_root / "processed"
    sql_output = output_root / "sql"
    reports = output_root / "reports"
    database = output_root / "workflow_intake.sqlite"
    pipeline = run_pipeline(FIXTURE, processed)
    database_result = build_database(
        input_path=processed / "workflow_items_validated.csv",
        findings_path=processed / "validation_findings.csv",
        traceability_path=processed / "transformation_traceability.csv",
        database_path=database,
    )
    sql_result = export_sql_results(database_path=database, output_dir=sql_output)
    report_result = generate_reports(
        validated_path=processed / "workflow_items_validated.csv",
        findings_path=processed / "validation_findings.csv",
        traceability_path=processed / "transformation_traceability.csv",
        sql_output_dir=sql_output,
        report_dir=reports,
    )
    return {
        "pipeline": pipeline,
        "database": database_result,
        "sql": sql_result,
        "reports": report_result,
        "database_path": database,
    }


def test_adversarial_end_to_end_preserves_every_row_in_valid_or_review_surface(
    tmp_path: Path,
) -> None:
    result = _run_complete(tmp_path / "first")
    database_result = result["database"]
    assert isinstance(database_result, dict)
    assert database_result["result"] == "PASS"
    assert database_result["intake_record_count"] == 15
    assert database_result["valid_record_count"] == 2
    assert database_result["review_required_record_count"] == 13
    assert (
        database_result["valid_record_count"] + database_result["review_required_record_count"]
        == 15
    )

    database_path = result["database_path"]
    assert isinstance(database_path, Path)
    connection = sqlite3.connect(database_path)
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        assert connection.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert connection.execute("SELECT COUNT(*) FROM workflow_intake_staging").fetchone() == (
            15,
        )
        assert connection.execute("SELECT COUNT(*) FROM workflow_items_valid").fetchone() == (2,)
        assert connection.execute(
            "SELECT COUNT(*) FROM workflow_intake_staging WHERE disposition='ReviewRequired'"
        ).fetchone() == (13,)
        assert connection.execute(
            "SELECT COUNT(DISTINCT source_locator) FROM workflow_intake_staging"
        ).fetchone() == (15,)
        assert (
            connection.execute("SELECT COUNT(*) FROM transformation_traceability").fetchone()[0]
            >= 15
        )
        duplicate_rows = connection.execute(
            "SELECT COUNT(*) FROM workflow_intake_staging WHERE item_id='WF-709'"
        ).fetchone()[0]
        assert duplicate_rows == 2
        assert connection.execute(
            "SELECT disposition FROM workflow_intake_staging WHERE item_id='BAD-708'"
        ).fetchone() == ("ReviewRequired",)
    finally:
        connection.close()

    reports = result["reports"]
    assert isinstance(reports, dict)
    assert reports["result"] == "PASS"
    reconciliation = reports["reconciliation"]
    assert isinstance(reconciliation, dict)
    assert all(reconciliation["checks"].values())


def test_adversarial_sql_and_reports_are_byte_deterministic(tmp_path: Path) -> None:
    _run_complete(tmp_path / "first")
    _run_complete(tmp_path / "second")
    assert _hashes(tmp_path / "first") == _hashes(tmp_path / "second")


def test_report_paths_support_repository_relative_and_external_outputs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from workflow_intake import reporting

    project_root = tmp_path / "project"
    _run_complete(project_root)
    monkeypatch.setattr(reporting, "ROOT", project_root)

    relative = generate_reports(
        validated_path=Path("processed/workflow_items_validated.csv"),
        findings_path=Path("processed/validation_findings.csv"),
        traceability_path=Path("processed/transformation_traceability.csv"),
        sql_output_dir=Path("sql"),
        report_dir=Path("relative-reports"),
    )
    assert all(not Path(output["path"]).is_absolute() for output in relative["outputs"])

    external_dir = tmp_path / "external-reports"
    external = generate_reports(
        validated_path=project_root / "processed" / "workflow_items_validated.csv",
        findings_path=project_root / "processed" / "validation_findings.csv",
        traceability_path=project_root / "processed" / "transformation_traceability.csv",
        sql_output_dir=project_root / "sql",
        report_dir=external_dir,
    )
    assert all(Path(output["path"]).is_absolute() for output in external["outputs"])


def test_custom_existing_database_requires_explicit_replace(tmp_path: Path) -> None:
    existing = tmp_path / "existing.sqlite"
    existing.write_bytes(b"do-not-replace")

    with pytest.raises(FileExistsError, match="Refusing to replace"):
        build_database(database_path=existing)

    assert existing.read_bytes() == b"do-not-replace"


def test_sqlite_rejects_impossible_date_in_constrained_valid_table(tmp_path: Path) -> None:
    result = _run_complete(tmp_path / "date-check")
    database_path = result["database_path"]
    assert isinstance(database_path, Path)
    connection = sqlite3.connect(database_path)
    try:
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "UPDATE workflow_items_valid SET submitted_date='2026-02-30' "
                "WHERE source_locator=(SELECT source_locator FROM workflow_items_valid LIMIT 1)"
            )
    finally:
        connection.close()


def test_sqlite_reconciles_findings_per_source_locator(tmp_path: Path) -> None:
    processed = tmp_path / "processed"
    run_pipeline(FIXTURE, processed)
    findings_path = processed / "validation_findings.csv"
    with findings_path.open("r", newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
        fieldnames = list(rows[0])
    removed_locator = rows[0]["source_locator"]
    retained = [row for row in rows if row["source_locator"] != removed_locator]
    with findings_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(retained)

    with pytest.raises(RuntimeError, match="reconciliation failed"):
        build_database(
            input_path=processed / "workflow_items_validated.csv",
            findings_path=findings_path,
            traceability_path=processed / "transformation_traceability.csv",
            database_path=tmp_path / "finding-mismatch.sqlite",
        )
