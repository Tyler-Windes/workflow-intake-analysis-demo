PRAGMA foreign_keys = ON;

CREATE TABLE workflow_intake_staging (
    source_locator TEXT PRIMARY KEY,
    input_row INTEGER,
    item_id TEXT NOT NULL,
    source TEXT NOT NULL,
    submitted_date TEXT NOT NULL,
    request_type TEXT NOT NULL,
    description TEXT NOT NULL,
    reported_priority TEXT NOT NULL,
    normalized_priority TEXT NOT NULL,
    assigned_team TEXT,
    status TEXT NOT NULL,
    resolution_notes TEXT,
    customer_impact TEXT NOT NULL,
    system_area TEXT NOT NULL,
    duplicate_of TEXT,
    missing_info_flag INTEGER CHECK (missing_info_flag IS NULL OR missing_info_flag IN (0, 1)),
    validation_status TEXT NOT NULL CHECK (validation_status IN ('Valid', 'Invalid')),
    human_review_status TEXT NOT NULL CHECK (human_review_status IN ('NotRequired', 'Required')),
    validation_issue_count INTEGER NOT NULL CHECK (validation_issue_count >= 0),
    validation_issues TEXT NOT NULL,
    disposition TEXT NOT NULL CHECK (disposition IN ('Valid', 'ReviewRequired')),
    record_json TEXT NOT NULL,
    CHECK (
        (disposition = 'Valid' AND validation_status = 'Valid'
            AND human_review_status = 'NotRequired' AND validation_issue_count = 0)
        OR
        (disposition = 'ReviewRequired' AND validation_status = 'Invalid'
            AND human_review_status = 'Required' AND validation_issue_count >= 1)
    )
);

CREATE TABLE workflow_items_valid (
    source_locator TEXT PRIMARY KEY REFERENCES workflow_intake_staging(source_locator),
    item_id TEXT NOT NULL UNIQUE
        CHECK (item_id GLOB 'WF-[0-9][0-9][0-9]' AND length(item_id) = 6),
    source TEXT NOT NULL CHECK (source IN ('email', 'form', 'chat', 'api')),
    submitted_date TEXT NOT NULL
        CHECK (date(submitted_date, '+0 days') IS NOT NULL
            AND submitted_date = date(submitted_date, '+0 days')),
    request_type TEXT NOT NULL CHECK (request_type IN (
        'Access Issue', 'Data Quality Issue', 'Process Exception',
        'Reporting Request', 'System Error', 'Other'
    )),
    description TEXT NOT NULL CHECK (length(trim(description)) >= 5),
    reported_priority TEXT NOT NULL,
    normalized_priority TEXT NOT NULL CHECK (normalized_priority IN ('High', 'Medium', 'Low')),
    assigned_team TEXT,
    status TEXT NOT NULL CHECK (status IN ('Open', 'In Progress', 'Closed')),
    resolution_notes TEXT,
    customer_impact TEXT NOT NULL CHECK (customer_impact IN ('High', 'Medium', 'Low')),
    system_area TEXT NOT NULL CHECK (system_area IN (
        'CRM', 'Data Quality', 'Identity', 'Integration', 'Reporting', 'Workflow'
    )),
    duplicate_of TEXT,
    duplicate_of_source_locator TEXT REFERENCES workflow_intake_staging(source_locator)
        DEFERRABLE INITIALLY DEFERRED,
    missing_info_flag INTEGER NOT NULL CHECK (missing_info_flag = 0),
    validation_status TEXT NOT NULL CHECK (validation_status = 'Valid'),
    human_review_status TEXT NOT NULL CHECK (human_review_status = 'NotRequired'),
    validation_issue_count INTEGER NOT NULL CHECK (validation_issue_count = 0),
    CHECK (duplicate_of IS NULL OR duplicate_of <> item_id),
    CHECK (
        (duplicate_of IS NULL AND duplicate_of_source_locator IS NULL)
        OR (duplicate_of IS NOT NULL AND duplicate_of_source_locator IS NOT NULL)
    ),
    CHECK (status NOT IN ('Open', 'In Progress') OR length(trim(coalesce(assigned_team, ''))) > 0),
    CHECK (status <> 'Closed' OR length(trim(coalesce(resolution_notes, ''))) > 0)
);

CREATE TABLE validation_findings (
    finding_id TEXT PRIMARY KEY,
    source_locator TEXT NOT NULL REFERENCES workflow_intake_staging(source_locator) ON DELETE CASCADE,
    item_id TEXT NOT NULL,
    rule_id TEXT NOT NULL,
    field_name TEXT,
    severity TEXT NOT NULL CHECK (severity IN ('error', 'warning')),
    finding_class TEXT NOT NULL CHECK (finding_class IN ('domain', 'schema')),
    stage_provenance TEXT NOT NULL,
    event_count INTEGER NOT NULL CHECK (event_count >= 1),
    constraint_id TEXT,
    message TEXT NOT NULL,
    original_value TEXT,
    normalized_value TEXT
);

CREATE TABLE transformation_traceability (
    trace_id TEXT PRIMARY KEY,
    source_locator TEXT NOT NULL REFERENCES workflow_intake_staging(source_locator) ON DELETE CASCADE,
    item_id TEXT NOT NULL,
    input_row INTEGER,
    field_name TEXT NOT NULL,
    original_value TEXT,
    normalized_value TEXT,
    transformation_rule_id TEXT NOT NULL,
    validation_rule_ids TEXT NOT NULL,
    finding_ids TEXT NOT NULL,
    finding_event_provenance TEXT NOT NULL,
    finding TEXT NOT NULL,
    output_record_identity TEXT NOT NULL
);

CREATE VIEW workflow_items AS
SELECT
    item_id, source, submitted_date, request_type, description, reported_priority,
    normalized_priority, assigned_team, status, resolution_notes, customer_impact,
    system_area, duplicate_of, missing_info_flag, validation_status,
    human_review_status, validation_issue_count
FROM workflow_intake_staging;

CREATE INDEX idx_staging_disposition ON workflow_intake_staging(disposition);
CREATE INDEX idx_staging_item_id ON workflow_intake_staging(item_id);
CREATE INDEX idx_valid_status ON workflow_items_valid(status);
CREATE INDEX idx_valid_priority ON workflow_items_valid(normalized_priority);
CREATE INDEX idx_valid_duplicate_locator ON workflow_items_valid(duplicate_of_source_locator);
CREATE INDEX idx_findings_locator ON validation_findings(source_locator);
CREATE INDEX idx_findings_rule ON validation_findings(rule_id);
CREATE INDEX idx_traceability_locator ON transformation_traceability(source_locator);
