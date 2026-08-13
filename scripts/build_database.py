from __future__ import annotations

import argparse
import json
from pathlib import Path

from workflow_intake.sqlite_store import (
    DEFAULT_DATABASE,
    DEFAULT_FINDINGS,
    DEFAULT_INPUT,
    DEFAULT_SQL_OUTPUT,
    DEFAULT_TRACEABILITY,
    build_database,
    export_sql_results,
)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build workflow-intake valid/review SQLite surfaces"
    )
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--findings", type=Path, default=DEFAULT_FINDINGS)
    parser.add_argument("--traceability", type=Path, default=DEFAULT_TRACEABILITY)
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE)
    parser.add_argument("--sql-output-dir", type=Path, default=DEFAULT_SQL_OUTPUT)
    parser.add_argument(
        "--replace-existing",
        action="store_true",
        help="Explicitly allow replacing an existing custom database target.",
    )
    args = parser.parse_args()
    database = build_database(
        input_path=args.input,
        findings_path=args.findings,
        traceability_path=args.traceability,
        database_path=args.database,
        replace_existing=args.replace_existing,
    )
    exports = export_sql_results(database_path=args.database, output_dir=args.sql_output_dir)
    print(json.dumps({"database": database, "sql_exports": exports}, indent=2))


if __name__ == "__main__":
    main()
