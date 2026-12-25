# Which requests are ready for the SQL report?

I built a Python and SQLite workflow to separate complete requests from records that still need a decision. Assigning a team to WF-005 fixed one problem. It still needed information from the requester.

Start with [the original CSV](data/raw/workflow_intake_sample.csv), find WF-005 on row 6 and compare its [two findings](data/examples/validation_findings.csv) with [the review list](reports/examples/sql/review_required_records.csv). The [reporting query](sql/03_kpi_queries.sql) keeps eligible and held records separate.

**Reproduce the decision.** After setup, run `python -m workflow_intake.pipeline` from the project root. Compare the generated findings for WF-005 and WF-007. In a separate copy of the CSV, set the assigned team on WF-005 to Operations. Repeat with `--input` and `--output-dir` pointing to your copy and a new results directory. Clear the missing information flag only after the required information is supplied. WF-007 should still be held for its missing resolution notes.

## Counting requests without counting one request twice

Thirty requests produce 38 rows if each finding is joined directly to its request. The 17 findings contain 20 events. [Group the findings first](docs/Count_the_requests.sql) to count each request once. For the original report, the eligible group is 21 and the review queue is nine.

After installing the project, run `python scripts/review_counts.py build/counts` with an empty output folder. The check rebuilds the database and reports for each of three stages in both file orders. Open `build/counts/comparison.json` to compare the results. The eligible count stays at 21 after the team assignment and reaches 22 when the missing information arrives. WF-007 stays in review. Choose a new output directory for a repeat run.

## Results for the 30-record run

WF-005 needed an assigned team and missing information. The first run found 21 reportable requests and nine in review. Assigning a team cleared one issue and kept the totals at 21 and nine. Supplying the missing information moved WF-005 to reporting, leaving 22 reportable and eight in review. WF-007 still needed closure notes. [Compare the three runs](https://tyler-windes.com/assets/project-evidence/intake-comparison.json).

**Eight requests still need attention.** Support needs to add resolution notes to WF-007. Open the final run’s review queue before using its eligible list. If the input has only headers, the report shows zero requests and asks you to check the input period. A zero count cannot tell you whether the export was complete.

The displayed WF-806/WF-807 fixture shows a reference to a target later in the file. A separate test runs the WF-911/WF-910 pair in both orders. [See the fixture](https://github.com/Tyler-Windes/workflow-intake-analysis-demo/blob/8beb564837c14ddb263dfb3eb17c143189740be2/tests/fixtures/workflow_edge_cases.csv#L7-L8) and [the order checks](https://github.com/Tyler-Windes/workflow-intake-analysis-demo/blob/8beb564837c14ddb263dfb3eb17c143189740be2/tests/test_core_validation.py#L136-L154). [Portfolio case](https://tyler-windes.com/projects/workflow-intake-analysis.html#order-example).

## The scenario

Inconsistent intake data can create false confidence. An unknown value may be silently converted into an affirmative fact, while records that still require context may be mixed into the same dataset as records that are ready for reporting.

Requests arrive by email, form, chat and API alert. The 30 example records include missing owners, conflicting priorities, incomplete closure notes and duplicate references.

The sample is deliberately imperfect. A record is not “fixed” just because the pipeline can normalize part of it. If the available information does not support a valid result, the record stays in a review queue with a specific finding.

## What I decided to validate

I defined rules for both individual fields and relationships across the full intake batch. The workflow checks:

- required fields, item-ID format, and real calendar dates;
- controlled values for priority, status, source, customer impact, and system area;
- ownership for active or in-progress work;
- resolution notes for closed work;
- unique item IDs, self-references, and duplicate targets; and
- consistent raw, cleaned, validated, API, and database representations.

One issue that stood out to me was how an unknown boolean value was handled. Converting an unclear value to true may make the record easier to process, but it also invents a fact that was not present in the source. I decided that the uncertainty needed to remain visible and the record should be routed for review instead.

That reflects how I approach analysis more broadly: I would rather preserve an honest uncertainty than create a cleaner result that cannot be supported. Values such as `false`, `no`, and `0` can safely become false. A missing or unrecognized value becomes null, produces a finding, and requires review.

Duplicate references also require the complete batch. A target can appear later in the input and still be valid, so checking only the rows already processed would make the answer depend on file order. The validator builds the complete identity set first, then evaluates uniqueness, self-reference, and target existence.

## How the workflow works

```text
source CSV
  -> normalization and validation
  -> cleaned records, validated records, findings, and traceability
  -> SQLite valid and review surfaces
  -> named SQL exports
  -> reconciled reports

local API -> the same validation core <- OpenAPI and Postman checks
```

The raw sample stays unchanged. Normalization preserves both the submitted value and the selected normalized value. Validation then separates records that meet the final contract from records that need attention. Both groups remain queryable: the valid table keeps strict constraints, while the review surface preserves exceptions without pretending they are ready for reporting.

Together, those choices prevent the workflow from manufacturing certainty. They preserve the original information, make changes auditable, and allow reliable records to be used without hiding the records that still need judgment or additional context.

Each field also receives a trace row containing its source location, original value, normalized value, transformation rule, related validation rules, and output identity. Findings have stable identities independent of message wording. This makes it possible to count a business issue once while retaining the stages where it was observed.

The database is generated rather than treated as source. Named SQL queries cover quality checks, summary counts, ownership and closure gaps, duplicate relationships, and controlled-value exceptions. The report generator reconciles Python outputs, SQLite contents, SQL exports, and Markdown summaries before it writes the final reports.

## Important problems I found and fixed

The first version exposed several useful design problems. Unknown booleans could be interpreted too aggressively, so I replaced that behavior with an explicit null-and-review path. Duplicate checks were sensitive to row order, so I moved them to full-batch validation. A single schema blurred raw input and generated state, so I split the contracts by stage and closed them to unexpected properties.

I also found that producing a report is not the same as proving it is current. A stale report can look convincing after the code or input has changed. The generated-artifact gate rebuilds the current outputs and checks the curated examples derived from them. Tests then verify the counts across the pipeline, database, SQL, reports, API, and OpenAPI contract.

## Results for the 30 requests

The current sample produces:

| Result | Meaning |
| --- | --- |
| 30 intake records | Every source row processed |
| 21 valid records | Records meeting the constrained final contract |
| 9 review-required records | Records retained with one or more findings |
| 17 canonical findings | Distinct data-quality issues counted by stable identity |
| 20 finding-stage events | Observations of those issues across processing stages |
| 420 traceability rows | Field-level lineage for 30 records across 14 tracked fields |
| 15 SQL exports | Named quality, summary, and gap queries executed |

The most useful result is the separation itself: questionable records stay visible without weakening the meaning of the valid dataset.

## Technology and skills used

- Python 3.11, Pydantic, JSON Schema Draft 2020-12, and deterministic CSV/JSON generation
- SQLite DDL, constraints, foreign keys, integrity checks, and named SQL reporting
- FastAPI with a generated OpenAPI 3.1 contract
- Local Postman collection and environment for request/response review
- Pytest unit, integration, contract, API, SQL, and end-to-end coverage
- Ruff formatting and linting, strict mypy, and GitHub Actions
- Systems analysis, requirements and acceptance criteria, data-quality validation, and workflow analysis
- SQL reconciliation, data modeling, implementation readiness, traceability, and technical/business communication

The repository includes repeatable generation, lint, formatting, type, test, SQL, report, API, OpenAPI, and Postman checks. GitHub Actions repeats the deterministic generation and Python quality gates for release branches and pull requests.

For a closer review, start with the [project overview](docs/project_overview.md), then use the compact guides for [requirements](docs/requirements.md), [validation and traceability](docs/validation_and_traceability.md), [architecture](docs/architecture.md), [SQL and reporting](docs/sql_and_reporting.md), and [API and testing](docs/api_and_testing.md). The [data dictionary](docs/data_dictionary.md) defines the record surfaces, and [lessons learned](docs/lessons_learned.md) explains the main tradeoffs.

## How to run it

Start with a clean Git checkout that has a commit. The generated artifact check compares rebuilt results with HEAD and seven tracked examples. An extracted ZIP can run the pipeline, but has no commit to compare against. Keep runtime databases and generated reports outside version control.

Use an isolated Python 3.11 environment from the repository root:

```powershell
python -m pip install --disable-pip-version-check -r requirements.lock.txt
python -m pip install --disable-pip-version-check --no-deps -e .
.\scripts\run_all.ps1
```

Command Prompt users can run `scripts\run_all.cmd`. The supported sequence checks generated artifacts, runs Ruff and strict mypy, and executes the test suite.

To inspect the local API:

```powershell
python -m uvicorn workflow_intake.api:app --app-dir src --host 127.0.0.1 --port 8000
```

The API provides health, single-record validation, and bounded batch validation endpoints. It intentionally binds to loopback and does not provide authentication or durable storage.

## How I used AI

I used AI-assisted tools to help brainstorm edge cases, draft and refactor parts of the implementation, suggest tests, and audit the code and documentation for consistency. I directed the project, defined the goals and business rules, reviewed the proposed changes and test results, checked the generated outputs, and made the final decisions.

I treated AI output as working material rather than evidence. The project's technical claims are supported by reproducible code, schemas, SQL, automated tests, CI, and reconciled results that can be checked directly from the repository.

## Limitations and next steps

The workflow runs locally with fictional requests. A reviewer decides how to handle incomplete or conflicting information. Live connections, production authentication and performance at scale are outside this exercise.

Possible extensions include configurable rule profiles, recorded reviewer decisions and tests with larger batches.
