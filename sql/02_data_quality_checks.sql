-- query: invalid_records
SELECT 'review_required' AS metric_scope, source_locator, item_id,
       validation_issue_count, human_review_status
FROM workflow_intake_staging
WHERE disposition = 'ReviewRequired'
ORDER BY input_row, source_locator;

-- query: active_missing_ownership
SELECT 'all_intake' AS metric_scope, source_locator, item_id, status, assigned_team
FROM workflow_intake_staging
WHERE status IN ('Open', 'In Progress')
  AND (assigned_team IS NULL OR trim(assigned_team) = '')
ORDER BY input_row, source_locator;

-- query: closed_missing_resolution_notes
SELECT 'all_intake' AS metric_scope, source_locator, item_id, status, resolution_notes
FROM workflow_intake_staging
WHERE status = 'Closed'
  AND (resolution_notes IS NULL OR trim(resolution_notes) = '')
ORDER BY input_row, source_locator;

-- query: review_required_records
SELECT 'review_required' AS metric_scope, source_locator, item_id,
       normalized_priority, system_area, missing_info_flag, validation_issue_count
FROM workflow_intake_staging
WHERE disposition = 'ReviewRequired'
ORDER BY input_row, source_locator;

-- query: finding_counts
SELECT 'all_intake' AS metric_scope, rule_id, finding_class, severity,
       COUNT(*) AS canonical_finding_count,
       SUM(event_count) AS finding_event_count
FROM validation_findings
GROUP BY rule_id, finding_class, severity
ORDER BY rule_id, finding_class, severity;
