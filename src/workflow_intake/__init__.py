"""Shared normalization and validation interface for workflow intake records."""

from .normalization import normalize_record
from .validation import validate_records
from .version import __version__


def run_pipeline(*args: object, **kwargs: object) -> dict[str, object]:
    """Run the canonical pipeline without importing the CLI module eagerly."""

    from .pipeline import run_pipeline as _run

    return _run(*args, **kwargs)  # type: ignore[arg-type]


def validate_workflow_item(
    record: dict[str, object], *, source_locator: str = "api:request"
) -> dict[str, object]:
    """Normalize and validate one raw workflow item."""

    from .pipeline import validate_workflow_item as _validate

    return _validate(record, source_locator=source_locator)


def validate_workflow_batch(
    records: list[dict[str, object]], *, source_prefix: str = "api:batch"
) -> dict[str, object]:
    """Normalize and validate a batch, including order-independent relationships."""

    from .pipeline import validate_workflow_batch as _validate

    return _validate(records, source_prefix=source_prefix)


__all__ = [
    "__version__",
    "normalize_record",
    "run_pipeline",
    "validate_records",
    "validate_workflow_batch",
    "validate_workflow_item",
]
