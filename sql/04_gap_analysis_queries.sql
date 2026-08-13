-- query: ownership_gaps
SELECT 'all_intake' AS metric_scope, source_locator, item_id, status,
       assigned_team, human_review_status
FROM workflow_intake_staging
WHERE status IN ('Open', 'In Progress')
  AND (assigned_team IS NULL OR trim(assigned_team) = '')
ORDER BY input_row, source_locator;

-- query: closure_gaps
SELECT 'all_intake' AS metric_scope, source_locator, item_id, status,
       resolution_notes, human_review_status
FROM workflow_intake_staging
WHERE status = 'Closed'
  AND (resolution_notes IS NULL OR trim(resolution_notes) = '')
ORDER BY input_row, source_locator;

-- query: duplicate_relationships
SELECT 'all_intake' AS metric_scope, child.source_locator, child.item_id,
       child.duplicate_of, parent.source_locator AS duplicate_target_locator,
       parent.request_type AS original_request_type
FROM workflow_intake_staging AS child
LEFT JOIN workflow_intake_staging AS parent
  ON parent.source_locator = (
      SELECT valid.duplicate_of_source_locator
      FROM workflow_items_valid AS valid
      WHERE valid.source_locator = child.source_locator
  )
WHERE child.duplicate_of IS NOT NULL
ORDER BY child.input_row, child.source_locator;

-- query: controlled_value_review_gaps
SELECT 'review_required' AS metric_scope, source_locator, item_id, source,
       request_type, normalized_priority, customer_impact, status, system_area
FROM workflow_intake_staging
WHERE disposition = 'ReviewRequired'
  AND (
      source NOT IN ('email', 'form', 'chat', 'api')
      OR request_type NOT IN (
          'Access Issue', 'Data Quality Issue', 'Process Exception',
          'Reporting Request', 'System Error', 'Other'
      )
      OR normalized_priority NOT IN ('High', 'Medium', 'Low')
      OR customer_impact NOT IN ('High', 'Medium', 'Low')
      OR status NOT IN ('Open', 'In Progress', 'Closed')
      OR system_area NOT IN (
          'CRM', 'Data Quality', 'Identity', 'Integration', 'Reporting', 'Workflow'
      )
  )
ORDER BY input_row, source_locator;
