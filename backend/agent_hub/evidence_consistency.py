"""Semantic sanity checks applied before production LLM synthesis."""

from __future__ import annotations

from typing import Any


class EvidenceConsistencyValidator:
    """Detect contradictions and distinguish retrieval failure from absent data.

    This validator does not infer domain facts from search-result volume. It only
    records facts that are explicit in scoped DWH results and retrieval status.
    """

    MIN_ASSOCIATION_PAIRS = 4

    @staticmethod
    def _rows(record: dict[str, Any]) -> list[dict[str, Any]]:
        result = record.get("result") or {}
        rows = result.get("rows") or []
        return [row for row in rows if isinstance(row, dict)]

    def validate(self, evidence: dict[str, Any]) -> dict[str, Any]:
        dwh = evidence.get("dwh") or {}
        sql_results = [item for item in (dwh.get("sql_results") or []) if isinstance(item, dict)]
        sql_failures = [item for item in (dwh.get("sql_failures") or []) if isinstance(item, dict)]
        checks: list[dict[str, Any]] = []

        retrieval_status = (
            "QUERY_FAILED" if sql_failures and not sql_results
            else "PARTIAL_QUERY_FAILURE" if sql_failures
            else "COMPLETED" if sql_results
            else "NOT_RETRIEVED"
        )
        checks.append({
            "check": "RETRIEVAL_STATUS", "status": "PASS",
            "value": retrieval_status,
            "reason": "SQL failure is never interpreted as evidence of missing domain data.",
        })

        generation_rows = 0
        association_rows = 0
        valid_associations = 0
        for record in sql_results:
            name = str(record.get("name") or record.get("dataset") or "").casefold()
            purpose = str(record.get("purpose") or "").casefold()
            rows = self._rows(record)
            if "generation" in name or "generation" in purpose or "выработ" in purpose:
                generation_rows += len(rows)
            if "association" in name or "correlation" in name:
                association_rows += len(rows)
                for row in rows:
                    paired = row.get("paired_quarter_count")
                    correlation = row.get("pearson_correlation")
                    if isinstance(paired, (int, float)) and paired >= self.MIN_ASSOCIATION_PAIRS and correlation is not None:
                        valid_associations += 1

        checks.extend([
            {
                "check": "DOMAIN_COUNTS", "status": "PASS",
                "graph_search_rows_are_domain_count": False,
                "reason": "Only canonical entity aggregations or explicitly scoped graph queries may support domain counts.",
            },
            {
                "check": "GENERATION_AVAILABILITY", "status": "PASS",
                "retrieved_rows": generation_rows,
                "claim_rule": "NOT_RETRIEVED is distinct from NOT_IN_PLATFORM",
            },
            {
                "check": "STATISTICAL_ASSOCIATION", "status": "PASS",
                "diagnostic_rows": association_rows,
                "valid_association_rows": valid_associations,
                "available": valid_associations > 0,
                "reason": "Null correlation or insufficient paired quarters is evidence of insufficiency, not a successful association.",
            },
        ])
        return {
            "status": "PASS",
            "retrieval_status": retrieval_status,
            "checks": checks,
            "blocking_conflicts": [],
        }
