# Architecture

## Data flow

```text
data/raw/workflow_intake_sample.csv
  -> shared Python normalization and validation core
  -> cleaned records
  -> validated records + findings + field-level traceability
  -> SQLite all-intake, valid, and review surfaces
  -> named SQL exports
  -> reconciled reports

FastAPI adapter -> same shared core <- OpenAPI and Postman contracts
                       ^
                       |
             automated tests and quality gates
```

The project uses one business-rule implementation for the file pipeline and local API. Text source, schemas, DDL, and SQL are reproducible inputs; the SQLite database is generated and disposable.

## Components

| Component | Responsibility | Deliberate boundary |
| --- | --- | --- |
| `src/workflow_intake/` | Models, normalization, validation, traceability, pipeline, reporting, SQLite support, and API adapter | Does not overwrite raw input or make final business decisions |
| `schemas/` | Stage-specific JSON contracts for raw, cleaned, validated, request, and response objects | Cross-record rules remain in the shared application layer |
| `sql/` | DDL plus named quality, summary, and gap queries | Focuses on reproducible analysis across documented scopes |
| `scripts/` | Database build, report/OpenAPI generation, artifact checking, and fail-fast wrappers | Generated outputs must reconcile before they are accepted |
| `openapi/` and `postman/` | Local HTTP contract and request/response examples | Loopback use only; no authentication or external integration |
| `tests/` | Unit, integration, schema, SQL, API, contract, and end-to-end checks | Passing tests support only the included code and synthetic sample |
| `.github/workflows/ci.yml` | Repeats deterministic generation and quality gates on GitHub Actions | Does not publish or deploy anything |

## Trust boundaries

The raw CSV is treated as untrusted input even though it is synthetic. A normalized value still has to pass validation. Records with findings remain outside the constrained valid table, and API requests must satisfy both closed request models and shared business rules.

Generated reports are trusted only when their inputs and counts reconcile. A human reviewer remains responsible for requirements, interpretation, and any real-world decision.

## Database design

The SQLite build keeps an all-intake table (`workflow_intake_staging`) keyed by source locator, a constrained valid table, and separate finding and traceability surfaces. This design lets malformed or duplicated item IDs remain reviewable without weakening the strict final table. Foreign keys, integrity checks, and record-count reconciliation run during every build.

## API design

The FastAPI layer is deliberately thin. It exposes health, single-record validation, and bounded batch validation while delegating normalization and rule evaluation to the same core as the file pipeline. OpenAPI is generated from the application and compared byte-for-byte, reducing the chance that documentation and behavior drift apart.
