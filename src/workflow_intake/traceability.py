from __future__ import annotations

from collections import defaultdict
from dataclasses import replace
from typing import Any

from .models import Finding, TraceEntry


def enrich_traceability(entries: list[TraceEntry], findings: list[Finding]) -> list[TraceEntry]:
    findings_by_key: dict[tuple[str, str], list[Finding]] = defaultdict(list)
    for finding in findings:
        findings_by_key[(finding.source_locator, finding.field)].append(finding)

    enriched: list[TraceEntry] = []
    matched: set[int] = set()
    for entry in entries:
        relevant = findings_by_key.get((entry.source_locator, entry.field), [])
        for finding in relevant:
            matched.add(id(finding))
        enriched.append(
            replace(
                entry,
                validation_rule_ids=tuple(dict.fromkeys(finding.rule_id for finding in relevant)),
                finding_ids=tuple(dict.fromkeys(finding.finding_id for finding in relevant)),
                finding_event_provenance=tuple(
                    dict.fromkeys(
                        f"{finding.finding_id}@{stage}"
                        for finding in relevant
                        for stage in finding.stage_provenance
                    )
                ),
                finding=" | ".join(finding.message for finding in relevant),
            )
        )

    input_rows = {entry.source_locator: entry.input_row for entry in entries}
    for finding in findings:
        if id(finding) in matched:
            continue
        output_identity = finding.item_id or f"UNRESOLVED:{finding.source_locator}"
        enriched.append(
            TraceEntry(
                item_id=finding.item_id,
                source_locator=finding.source_locator,
                input_row=input_rows.get(finding.source_locator),
                field=finding.field,
                original_value=finding.original_value,
                normalized_value=finding.normalized_value,
                transformation_rule_id="NONE",
                validation_rule_ids=(finding.rule_id,),
                finding_ids=(finding.finding_id,),
                finding_event_provenance=tuple(
                    f"{finding.finding_id}@{stage}" for stage in finding.stage_provenance
                ),
                finding=finding.message,
                output_record_identity=output_identity,
            )
        )
    return enriched


def trace_rows(entries: list[TraceEntry]) -> list[dict[str, Any]]:
    return [entry.as_dict() for entry in entries]
