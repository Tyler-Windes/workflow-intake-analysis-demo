"""Generate the deterministic OpenAPI 3.1 document for the local API."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
OUTPUT = ROOT / "openapi" / "openapi.json"

if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from workflow_intake.api import app  # noqa: E402


def generated_openapi_bytes() -> bytes:
    """Return the canonical checked-in representation."""

    document = app.openapi()
    if not str(document.get("openapi", "")).startswith("3.1."):
        raise RuntimeError("The generated API contract must use OpenAPI 3.1.")
    return (json.dumps(document, indent=2, sort_keys=True) + "\n").encode("utf-8")


def main() -> None:
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_bytes(generated_openapi_bytes())
    print(f"Wrote {OUTPUT}")


if __name__ == "__main__":
    main()
