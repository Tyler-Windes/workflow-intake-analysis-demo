# API and testing

## Local API

The FastAPI layer exposes the same normalization and validation rules used by the batch pipeline through a local contract.

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Confirm that the local process is responding. |
| `POST` | `/workflow-items/validate` | Normalize and validate one synthetic intake record. |
| `POST` | `/workflow-items/batch-validate` | Validate a bounded batch, including complete-set identity and duplicate-reference rules. |

Start it from the repository root:

```powershell
python -m uvicorn workflow_intake.api:app --app-dir src --host 127.0.0.1 --port 8000
```

The explicit loopback bind keeps the demonstration local. The service has no authentication, durable persistence, multi-user behavior, or public endpoint and should not receive real sensitive data.

## Response behavior

A valid request returns a normalized native-JSON record, findings and traceability collections, and an explicit review flag. A shaped but domain-invalid request returns HTTP `422` with structured findings; a missing or unknown value is not replaced with an invented fact.

Batch requests are evaluated as a complete set. This allows later duplicate targets to resolve and lets the API reject duplicate IDs, self-references, and missing targets consistently with the file pipeline. Invalid rows return with stable batch locators and are not persisted or merged.

Malformed JSON returns `400`, unsupported media types return `415`, and unexpected internal failures return `500` without exposing local paths or stack traces.

## OpenAPI and Postman

`openapi/openapi.json` is an OpenAPI 3.1 document generated from the application. Tests compare the checked-in bytes with a fresh generation so a contract change cannot silently drift from the implementation.

The local Postman collection and environment cover health, valid and invalid single-record cases, valid and invalid batch cases, malformed JSON, and unsupported media type behavior. Structural tests confirm loopback-only URLs, absence of authentication or secrets, required cases, and response assertions. Newman is a separate local runtime check because it starts a loopback service.

## Automated coverage

The pytest suite covers:

- normalization of controlled values and safe boolean handling;
- required, date, ownership, closure, identity, and duplicate-reference rules;
- row-order independence and adversarial batch cases;
- raw, cleaned, validated, API request, and API response schemas;
- deterministic generated files and stale-output detection;
- SQLite constraints, foreign keys, valid/review separation, and SQL results;
- report reconciliation;
- FastAPI status codes, response shapes, and shared-rule behavior;
- OpenAPI generation and contract consistency; and
- Postman collection and environment structure.

## Quality gates and CI

Run the complete local sequence with:

```powershell
.\scripts\run_all.ps1
```

It checks generated artifacts, Ruff linting, Ruff formatting, strict mypy, and pytest. `scripts\run_all.cmd` provides the equivalent Command Prompt entry point. Both wrappers stop on the first failed native command.

GitHub Actions uses Python 3.11, pinned dependencies, read-only repository permissions, and the same deterministic generation and Python quality gates used locally.
