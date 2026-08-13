from __future__ import annotations

import argparse
from pathlib import Path

from workflow_intake.reporting import (
    FINDINGS_PATH,
    REPORT_DIR,
    TRACEABILITY_PATH,
    VALIDATED_PATH,
    result_json,
)
from workflow_intake.sqlite_store import DEFAULT_SQL_OUTPUT


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate reconciled workflow-intake reports")
    parser.add_argument("--validated", type=Path, default=VALIDATED_PATH)
    parser.add_argument("--findings", type=Path, default=FINDINGS_PATH)
    parser.add_argument("--traceability", type=Path, default=TRACEABILITY_PATH)
    parser.add_argument("--sql-output-dir", type=Path, default=DEFAULT_SQL_OUTPUT)
    parser.add_argument("--report-dir", type=Path, default=REPORT_DIR)
    args = parser.parse_args()
    print(
        result_json(
            validated_path=args.validated,
            findings_path=args.findings,
            traceability_path=args.traceability,
            sql_output_dir=args.sql_output_dir,
            report_dir=args.report_dir,
        ),
        end="",
    )


if __name__ == "__main__":
    main()
