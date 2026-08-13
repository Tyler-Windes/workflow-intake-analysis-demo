# Validation and traceability

## Why both matter

Normalization makes values consistent, but it does not make them true. Validation asks whether the normalized record satisfies the documented rules. Traceability explains how the project reached that answer.

The workflow keeps these responsibilities separate so a mapping cannot silently turn a questionable input into a valid business fact.

## Processing sequence

1. Read the synthetic CSV without rewriting it and assign each row a stable source locator.
2. Preserve submitted values and apply named normalization rules.
3. Validate the cleaned representation with its stage schema.
4. Apply required-field, controlled-value, date, ownership, closure, identity, and complete-batch reference rules.
5. Create canonical findings for every unresolved problem.
6. Derive the review and validation states from those findings.
7. Validate the final representation and verify that the issue count matches its issue list.
8. Write deterministic cleaned, validated, finding, and traceability artifacts.

## Explicit uncertainty

Recognized boolean forms are handled conservatively. `true`, `yes`, and `1` become true; `false`, `no`, and `0` become false. Missing or unsupported values become null, create a finding, and require review. This is safer than selecting a default that could invent an affirmative fact.

Controlled text values behave similarly. An unsupported priority or system area can be labeled as needing review during normalization, but that label does not qualify as a valid final value.

## Complete-batch rules

Some decisions cannot be made from one row at a time. Item IDs must be unique, a duplicate reference cannot point to the same item, and a target must exist uniquely somewhere in the complete set. The validator builds the complete identity context before checking relationships, so a target is valid whether it appears earlier or later in the file.

JSON Schema handles object shape, native types, required properties, formats, and enums. Cross-record identity and reference checks remain in application code because forcing them into a per-record schema would hide the full-set dependency.

## Valid and review surfaces

A record with a blocking finding is retained as review-required. It does not enter the constrained valid table, and the project does not silently repair or discard it. This preserves two useful views:

- a strict surface for records that meet the documented contract; and
- a review surface for exceptions that still need explanation or correction.

The included sample produces 21 valid and 9 review-required records.

## Stable finding identity

A domain finding is identified by its source locator, available item ID, field, rule, and class—not by its message text. The same issue can be observed during more than one stage without being counted as multiple business problems. Stage provenance and event count preserve the diagnostic detail.

For the synthetic sample, 17 canonical findings represent 20 stage observations. Three findings were seen at two stages. This distinction keeps reporting stable while still showing where each problem appeared.

## Field-level lineage

The generated `data/processed/transformation_traceability.csv` and its JSON companion connect each input field to:

- the original and normalized values;
- the transformation rule;
- related validation rules and findings;
- processing-stage observations; and
- the final output identity or unresolved source locator.

The current sample contains 420 traceability rows. A representative snapshot is committed at `data/examples/transformation_traceability.csv`; running the pipeline creates the full files. Every record has traceability, and reconciliation fails if a trace or finding points to an unknown source locator.

## Reproducibility checks

The generated-artifact check rebuilds the output set and checks the curated examples derived from it. Database and report generation then verify that valid plus review equals total intake, SQL counts match Python counts, record issue counts match canonical findings, and every generated summary agrees with its source. A readable report is accepted only when that chain reconciles.
