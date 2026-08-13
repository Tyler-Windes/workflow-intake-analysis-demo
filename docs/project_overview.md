# Project overview

## The problem

A fictional operations team receives work through email, forms, chat, and API alerts. The records are useful, but the intake is inconsistent: priorities and system areas vary, active work can lack ownership, closed work can lack resolution notes, and duplicate references can be ambiguous.

The risk is not just untidy data. If those records flow directly into reporting, a summary can appear more reliable than the underlying queue. This project treats data-quality review as part of the workflow rather than as cleanup after reporting.

## What the project does

The project processes a 30-record synthetic CSV through a shared Python normalization and validation core. It produces:

- cleaned and validated record sets;
- structured findings for records that need review;
- field-level transformation traceability;
- a disposable SQLite database with separate valid and review surfaces;
- 15 named SQL exports and reconciled Markdown summaries; and
- a loopback-only FastAPI interface described by OpenAPI and exercised with local Postman examples.

The same business rules serve both batch processing and the API. This avoids creating one set of answers for the CSV workflow and another for API requests.

## The main design choices

The raw sample is preserved. Normalized values are written separately and remain linked to the original input. Missing or unrecognized booleans become null and require review; they are never interpreted as true. Duplicate relationships are checked against the complete batch so a target can resolve even when it appears later in the file.

Records with findings remain queryable, but they do not enter the constrained valid table. Stable finding identities prevent the same business issue from being counted more than once simply because it was observed at multiple processing stages.

Generated results are treated as derived artifacts. The validation sequence rebuilds them, compares them with the checked-in copies, runs the SQL, and reconciles counts across Python, SQLite, reports, and API contracts.

## Sample readback

The included synthetic sample produces 21 valid records and 9 review-required records from 30 inputs. The review set contains 17 canonical findings observed across 20 processing-stage events. The pipeline writes 420 field-level traceability rows and executes 15 named SQL queries.

Those numbers explain the behavior of this sample and can be reproduced from the included source and rules.

## Suggested review path

1. Start with the repository `README.md` for the project story and run commands.
2. Read [requirements](requirements.md) for the rules and acceptance examples.
3. Use the [data dictionary](data_dictionary.md) for field meaning and representation.
4. Follow [validation and traceability](validation_and_traceability.md) to see how exceptions remain explainable.
5. Review [architecture](architecture.md), [SQL and reporting](sql_and_reporting.md), and [API and testing](api_and_testing.md) for implementation evidence.
6. Finish with [lessons learned](lessons_learned.md) for the decisions and tradeoffs behind the implementation.
