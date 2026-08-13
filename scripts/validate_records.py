"""Backward-compatible validation entry point using the shared deterministic pipeline."""

from workflow_intake.pipeline import run_pipeline


def main() -> None:
    result = run_pipeline()
    print(
        f"Wrote {result['record_count']} validated records; "
        f"{result['invalid_record_count']} require review"
    )


if __name__ == "__main__":
    main()
