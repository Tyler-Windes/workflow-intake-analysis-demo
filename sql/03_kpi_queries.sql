-- query: summary_metrics
SELECT
    'all_intake_with_valid_review_split' AS metric_scope,
    COUNT(*) AS total_records,
    COUNT(*) AS total_intake_records,
    COALESCE(SUM(CASE WHEN disposition = 'Valid' THEN 1 ELSE 0 END), 0) AS valid_records,
    COALESCE(SUM(CASE WHEN disposition = 'ReviewRequired' THEN 1 ELSE 0 END), 0) AS invalid_records,
    COALESCE(SUM(CASE WHEN disposition = 'ReviewRequired' THEN 1 ELSE 0 END), 0) AS review_required_records,
    COALESCE(SUM(CASE WHEN duplicate_of IS NOT NULL THEN 1 ELSE 0 END), 0) AS duplicate_references,
    COALESCE(SUM(CASE WHEN status <> 'Closed' AND customer_impact = 'High' THEN 1 ELSE 0 END), 0)
        AS unresolved_high_impact_records,
    (SELECT COUNT(*) FROM validation_findings) AS canonical_findings,
    (SELECT coalesce(SUM(event_count), 0) FROM validation_findings) AS finding_events
FROM workflow_intake_staging;

-- query: status_counts
SELECT 'all_intake' AS metric_scope, status, COUNT(*) AS item_count
FROM workflow_intake_staging
GROUP BY status
ORDER BY status;

-- query: priority_counts
SELECT 'all_intake' AS metric_scope, normalized_priority, COUNT(*) AS item_count
FROM workflow_intake_staging
GROUP BY normalized_priority
ORDER BY normalized_priority;

-- query: source_counts
SELECT 'all_intake' AS metric_scope, source, COUNT(*) AS item_count
FROM workflow_intake_staging
GROUP BY source
ORDER BY source;

-- query: system_area_counts
SELECT 'all_intake' AS metric_scope, system_area, COUNT(*) AS item_count
FROM workflow_intake_staging
GROUP BY system_area
ORDER BY system_area;

-- query: closure_documentation
SELECT
    'all_intake_closed_records' AS metric_scope,
    COUNT(*) AS closed_records,
    COALESCE(SUM(CASE WHEN resolution_notes IS NOT NULL AND trim(resolution_notes) <> '' THEN 1 ELSE 0 END), 0)
        AS closed_with_notes,
    COALESCE(SUM(CASE WHEN resolution_notes IS NULL OR trim(resolution_notes) = '' THEN 1 ELSE 0 END), 0)
        AS closed_without_notes
FROM workflow_intake_staging
WHERE status = 'Closed';
