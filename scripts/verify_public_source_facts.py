"""Read-only cross-check of the latest parser source projections."""
from __future__ import annotations

import json

from sqlalchemy import text

from backend.analytics.service import engine


def verify() -> list[dict]:
    with engine().connect() as conn:
        rows = conn.execute(text("""
            SELECT p.source_id, COUNT(DISTINCT f.canonical_fact_id) AS facts,
                   COUNT(*) AS provenance_rows, COUNT(DISTINCT f.entity_id) AS entities,
                   COUNT(*) FILTER (WHERE f.unit IS NULL) AS missing_units,
                   COUNT(*) FILTER (WHERE f.observation_date IS NULL) AS missing_dates,
                   COUNT(*) FILTER (WHERE f.canonical_metadata->>'award_status' = 'REPORTED_WINNER')
                       AS reported_winner_facts
            FROM fact_provenance p
            JOIN fact_observation f ON f.canonical_fact_id=p.canonical_fact_id
            WHERE p.source_id IN ('src_data_egov_water', 'src_korem', 'src_samruk_energy')
            GROUP BY p.source_id ORDER BY p.source_id
        """)).mappings().all()
    result = [dict(row) for row in rows]
    by_source = {row["source_id"]: row for row in result}
    egov = by_source["src_data_egov_water"]
    korem = by_source["src_korem"]
    samruk = by_source["src_samruk_energy"]
    if (egov["facts"], egov["provenance_rows"], egov["entities"],
            egov["missing_units"], egov["missing_dates"]) != (69, 69, 23, 69, 69):
        raise AssertionError("DATA_EGOV_DWH_PROVENANCE_OR_SEMANTICS_MISMATCH")
    if (korem["facts"], korem["provenance_rows"], korem["entities"],
            korem["reported_winner_facts"]) != (10, 10, 5, 10):
        raise AssertionError("KOREM_DWH_AWARDS_MISMATCH")
    if (samruk["facts"], samruk["provenance_rows"]) != (1, 1):
        raise AssertionError("SAMRUK_DWH_PROVENANCE_MISMATCH")
    return result


if __name__ == "__main__":
    print(json.dumps({"status": "PASS", "sources": verify()}, ensure_ascii=False))
