"""Rebuild three intake decisions in both file orders and verify every count."""

from __future__ import annotations

import argparse
import csv
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

from workflow_intake.pipeline import run_pipeline
from workflow_intake.reporting import generate_reports
from workflow_intake.sqlite_store import build_database, export_sql_results

SOURCE = Path(__file__).resolve().parents[1] / "data/raw/workflow_intake_sample.csv"
STAGES = ("original", "team-assigned", "information-received")


def run_case(folder: Path, step: int, reverse: bool) -> dict[str, Any]:
    """Use copies of the original requests. Never alter the input file."""
    folder.mkdir()
    with SOURCE.open(encoding="utf-8-sig", newline="") as handle:
        records = list(csv.DictReader(handle))
    request = next(row for row in records if row["item_id"] == "WF-005")
    if step >= 1:
        request["assigned_team"] = "Operations"
    if step == 2:
        request["missing_info_flag"] = "false"
    if reverse:
        records.reverse()
    sample = folder / "intake.csv"
    with sample.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(records[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)
    manifest = run_pipeline(sample, folder / "output")
    outputs = manifest["outputs"]
    validated = Path(outputs["validated_csv"]["path"])
    findings = Path(outputs["findings_csv"]["path"])
    trace = Path(outputs["traceability_csv"]["path"])
    database = folder / "result.sqlite"
    build = build_database(
        input_path=validated,
        findings_path=findings,
        traceability_path=trace,
        database_path=database,
    )
    exports = export_sql_results(database_path=database, output_dir=folder / "sql")
    reports = generate_reports(
        validated_path=validated,
        findings_path=findings,
        traceability_path=trace,
        sql_output_dir=folder / "sql",
        report_dir=folder / "reports",
    )
    if build.get("result") != "PASS" or reports.get("result") != "PASS":
        raise ValueError(f"Database or report generation failed for {folder.name}")
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
        rows, requests = db.execute(
            "SELECT COUNT(*), COUNT(DISTINCT source_locator) "
            "FROM workflow_intake_staging LEFT JOIN validation_findings USING(source_locator)"
        ).fetchone()
        totals = db.execute("SELECT COUNT(*), SUM(event_count) FROM validation_findings").fetchone()
        held = [
            r[0]
            for r in db.execute(
                "SELECT item_id FROM workflow_intake_staging "
                "WHERE disposition != 'Valid' ORDER BY item_id"
            )
        ]
        codes = db.execute(
            "SELECT item_id, rule_id FROM validation_findings "
            "WHERE item_id IN ('WF-005','WF-007') ORDER BY item_id, rule_id"
        ).fetchall()
    ready = manifest["valid_record_count"]
    if not (
        requests == manifest["record_count"] == 30
        and rows == (38, 37, 37)[step]
        and totals == (17 - step, 20 - step)
        and ready == (21, 21, 22)[step]
        and len(held) == manifest["invalid_record_count"] == 30 - ready
        and "WF-007" in held
        and ("WF-005" in held) == (step < 2)
        and sum(item == "WF-005" for item, _ in codes) == 2 - step
    ):
        raise ValueError(f"Unexpected report in {folder.name}: {rows=}, {totals=}, {held=}")
    return {
        "requests": requests,
        "eligible": ready,
        "held": held,
        "joined_rows": rows,
        "findings": totals[0],
        "events": totals[1],
        "remaining_rules": codes,
        "sql_queries": exports["query_count"],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="A new or empty output directory")
    root = parser.parse_args().destination.resolve()
    if root.exists() and (not root.is_dir() or any(root.iterdir())):
        parser.error("Choose an empty directory to preserve the previous run.")
    root.mkdir(parents=True, exist_ok=True)
    results = {}
    for step, name in enumerate(STAGES):
        original = run_case(root / name, step, reverse=False)
        reversed_rows = run_case(root / f"{name}-reversed", step, reverse=True)
        if original != reversed_rows:
            raise ValueError(f"Reversing the file changed the decision at {name}.")
        results[name] = original
    summary = json.dumps(results, indent=2)
    (root / "comparison.json").write_text(summary + "\n", encoding="utf-8", newline="\n")
    print(summary)


if __name__ == "__main__":
    main()
