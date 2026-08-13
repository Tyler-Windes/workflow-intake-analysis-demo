# SQL and reporting

## Purpose

SQLite and SQL provide an executable way to inspect the synthetic workflow after validation. They show that record states, findings, and summaries can be constrained, queried, and reconciled outside the Python objects that created them.

## Build sequence

After the pipeline creates its processed files, run:

```powershell
python scripts/build_database.py
python scripts/generate_reports.py
```

The first command creates `build/workflow_intake.sqlite`, enables foreign keys, loads the generated records, runs integrity checks, and executes every named query. The second command reconciles the outputs before writing Markdown reports.

The database is ignored because it can be rebuilt. The DDL, deterministic loader, synthetic source, and named SQL files are the reviewable sources.

## Database surfaces

- `workflow_intake_staging` retains every input row under a stable source locator.
- `workflow_items_valid` contains only records satisfying the final field, type, state, and conditional constraints.
- review records remain available separately instead of being discarded or admitted to the valid table.
- `validation_findings` stores canonical issues and stage provenance.
- `transformation_traceability` links submitted and normalized values to their rules and output identities.

The build verifies SQLite integrity, foreign-key relationships, and the equation `all intake = valid + review`.

## Named queries

The project executes 15 named queries from three files:

- data quality: invalid records, missing ownership, missing closure notes, review-required records, and finding counts;
- summaries: total/valid/review counts, status, priority, source, system area, and closure documentation; and
- gap analysis: ownership, closure, duplicate relationships, and controlled-value exceptions.

Each query produces a deterministic CSV under `reports/generated/sql/`, making the result easy to inspect and trace back to its statement. The full directory is generated on demand; the public tree retains `reports/examples/sql/summary_metrics.csv` and `reports/examples/sql/review_required_records.csv` as focused examples.

## Reconciliation

Before report generation succeeds, the project checks that:

- the validated record count matches the all-intake SQL scope;
- valid plus review equals total intake;
- valid, review, and review-detail counts agree across Python and SQL;
- canonical-finding and stage-event totals match the finding source;
- every record's issue count matches its canonical issue list;
- every record has traceability; and
- no finding or trace points to an unknown source locator.

The synthetic sample reconciles at 30 total records, 21 valid records, 9 review-required records, 17 canonical findings, 20 stage events, and 420 traceability rows.

## Generated reports

The generated reports cover data-quality findings, sample summary counts, SQL export inventory, transformation-rule totals, reconciliation checks, and a short stakeholder summary. The public tree retains `reports/sample_summary.md` as the concise reader-facing example. Each report separates observed results from interpretation and recommendation.

The counts are generated, not manually maintained. If a rule, source file, or query changes, the supported workflow rebuilds the dependent artifacts and fails when the checked-in versions are stale.
