# Data dictionary

## Representation rules

- JSON uses native `true` and `false`; an unknown cleaned boolean is `null`.
- CSV stores booleans as lowercase text and null as an empty cell.
- Dates use `YYYY-MM-DD` and must be real calendar dates.
- Optional text is trimmed and becomes an empty CSV cell or JSON `null`, depending on the representation.
- `Needs Review` marks an unsupported mapped value. It is not a valid final classification.
- Submitted values remain available even when a normalized field is created.

## Workflow-item fields

| Field | Meaning and rule |
| --- | --- |
| `item_id` | Required `WF-NNN` identity; unique across the complete input set. |
| `source` | Required intake channel: `email`, `form`, `chat`, or `api`. |
| `submitted_date` | Required real calendar date in ISO format. |
| `request_type` | Business label such as Access Issue, Data Quality Issue, Process Exception, Reporting Request, System Error, or Other. |
| `description` | Required trimmed description with enough content to be meaningful. |
| `reported_priority` | Original submitted priority, retained for comparison and traceability. |
| `normalized_priority` | Generated `High`, `Medium`, or `Low`; unsupported values enter review. |
| `assigned_team` | Required when status is `Open` or `In Progress`. |
| `status` | Controlled `Open`, `In Progress`, or `Closed` value. |
| `resolution_notes` | Required when status is `Closed`. |
| `customer_impact` | Controlled `High`, `Medium`, or `Low` value. |
| `system_area` | Controlled `CRM`, `Data Quality`, `Identity`, `Integration`, `Reporting`, or `Workflow` value. |
| `duplicate_of` | Optional item reference; cannot point to self and must resolve uniquely in the complete set. |
| `missing_info_flag` | Required source value normalized to true, false, or null. Missing, unknown, or true values require review under the implemented rules. |
| `human_review_status` | Generated `NotRequired` or `Required` state. |
| `validation_status` | Generated `Valid` only when there is no blocking finding; otherwise `Invalid`. |
| `validation_issue_count` | Number of canonical findings assigned to the record. |
| `validation_issues` | Stable reader-oriented summary of the record's findings. |
| `source_locator` | Stable source identity used even when an item ID is malformed or duplicated. |

The Python model definitions and stage schemas control the exact field sets and types.

## Finding fields

| Field | Meaning |
| --- | --- |
| `finding_id` | Deterministic identifier derived from the finding's stable identity. |
| `rule_id` | Stable rule name, such as `BOOL-UNKNOWN` or `OWNERSHIP-REQUIRED`. |
| `severity` | Structured `error` or `warning` value. |
| `finding_class` | Domain or schema classification. |
| `stage_provenance` | Processing stages that observed the same canonical issue. |
| `event_count` | Number of stage observations represented by the canonical finding. |
| `constraint_id` | Schema constraint discriminator when applicable. |
| `item_id` / `source_locator` | Record identity and stable input reference. |
| `field` | Field responsible for the finding. |
| `message` | Business-readable explanation. |
| `original_value` / `normalized_value` | Submitted and candidate normalized values. |

Finding identity does not depend on descriptive message wording. That keeps counts stable when an explanation improves.

## Traceability fields

Each field-level trace row records the item and source locator, original and normalized values, transformation rule, related validation rules, finding IDs, stage-event links, explanatory text, and output identity. The sample contains 420 rows because 14 tracked fields are represented for each of 30 records. A compact snapshot is retained at `data/examples/transformation_traceability.csv`; a run writes the full current output under `data/processed/`.

## SQLite surfaces

`workflow_intake_staging` retains every input row by source locator. `workflow_items_valid` accepts only rows that satisfy the final constraints. Review records, findings, and traceability stay queryable in their own surfaces. The database is generated from the DDL, source data, and deterministic build process.
