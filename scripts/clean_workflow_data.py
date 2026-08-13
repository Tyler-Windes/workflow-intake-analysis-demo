"""Backward-compatible cleaner entry point using the shared deterministic pipeline."""

from workflow_intake.pipeline import run_pipeline


def main() -> None:
    result = run_pipeline()
    print(f"Wrote {result['record_count']} cleaned records")


if __name__ == "__main__":
    main()
