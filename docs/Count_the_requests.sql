-- Each staging row represents one intake request. Aggregate findings before joining.
WITH problems AS (
  SELECT source_locator, COUNT(*) AS finding_count, SUM(event_count) AS events
  FROM validation_findings GROUP BY source_locator
)
SELECT s.disposition, COUNT(*) AS requests, SUM(COALESCE(finding_count,0)) AS findings,
       SUM(COALESCE(events,0)) AS events
FROM workflow_intake_staging AS s LEFT JOIN problems USING(source_locator)
GROUP BY s.disposition ORDER BY s.disposition;
