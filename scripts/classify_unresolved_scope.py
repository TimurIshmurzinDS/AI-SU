"""Classify legacy DWH facts without widening the Ile--Balkhash application scope.

The script is read-only unless ``--apply`` is supplied.  It never deletes facts:
legacy hidden/superseded entities become OUT_OF_SCOPE, while facts carrying an
explicit full-region Kazhydromet locator become BASIN_DIRECT.  Jambyl remains
unresolved unless an allowed district is explicitly present in the evidence.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[1]
PARSER_ROOT = ROOT / "AI-For-Energy-parser"
sys.path[:0] = [str(ROOT), str(PARSER_ROOT)]

from backend.analytics.service import engine
from src.scope.hydro_scope import TARGET_JAMBYL_DISTRICTS, normalize_jambyl_district

OUT = PARSER_ROOT / "storage" / "orchestration" / "audit"

SCOPE_CASE = """
CASE
  WHEN b.entity_id IS NOT NULL THEN 'BASIN_ENTITY_LINKED'
  WHEN o.canonical_metadata->>'scope_status' = 'BASIN_DIRECT' THEN 'BASIN_DIRECT'
  WHEN o.canonical_metadata->>'scope_status' = 'NATIONAL_CONTEXT' THEN 'NATIONAL_CONTEXT'
  WHEN o.canonical_metadata->>'scope_status' = 'GLOBAL_CONTEXT' THEN 'GLOBAL_CONTEXT'
  WHEN o.canonical_metadata->>'scope_status' = 'OUT_OF_SCOPE' THEN 'OUT_OF_SCOPE'
  WHEN e.metadata->>'scope_status' = 'OUT_OF_SCOPE' THEN 'OUT_OF_SCOPE'
  ELSE 'UNRESOLVED_SCOPE'
END
"""


def _dict_rows(connection, query: str, parameters: dict | None = None) -> list[dict[str, Any]]:
    return [dict(row._mapping) for row in connection.execute(text(query), parameters or {})]


def _scope_counts(connection) -> list[dict[str, Any]]:
    return _dict_rows(
        connection,
        f"""
        SELECT lower(s.source_name) source, {SCOPE_CASE} scope_class,
               COUNT(DISTINCT o.canonical_fact_id) fact_count,
               COUNT(DISTINCT o.entity_id) entity_count
        FROM fact_observation o
        JOIN dim_entity e ON e.entity_id=o.entity_id
        LEFT JOIN bridge_hydro_scope_entity b ON b.entity_id=o.entity_id
        JOIN fact_provenance fp ON fp.canonical_fact_id=o.canonical_fact_id
        JOIN dim_source s ON s.source_id=fp.source_id
        GROUP BY 1,2 ORDER BY 1,2
        """,
    )


def _cumulative_transition_counts(connection) -> list[dict[str, Any]]:
    return _dict_rows(
        connection,
        """
        SELECT scope_reason, scope_status, COUNT(*) fact_count,
               COUNT(DISTINCT entity_id) entity_count
        FROM (
          SELECT o.entity_id,
                 COALESCE(o.canonical_metadata->>'scope_reason', e.metadata->>'scope_reason') scope_reason,
                 COALESCE(o.canonical_metadata->>'scope_status', e.metadata->>'scope_status') scope_status
          FROM fact_observation o JOIN dim_entity e ON e.entity_id=o.entity_id
        ) q
        WHERE scope_reason IS NOT NULL
        GROUP BY 1,2 ORDER BY 1,2
        """,
    )


def _unresolved_rows(connection) -> list[dict[str, Any]]:
    return _dict_rows(
        connection,
        f"""
        SELECT o.canonical_fact_id, o.entity_id, e.entity_type, e.canonical_name,
               COALESCE(e.metadata, '{{}}'::jsonb) entity_metadata,
               COALESCE(o.canonical_metadata, '{{}}'::jsonb) fact_metadata,
               p.parameter_name, o.observation_date, o.value_numeric, o.value_text,
               o.value_json, o.unit, lower(s.source_name) source,
               fp.asset_id, to_jsonb(d) document_row
        FROM fact_observation o
        JOIN dim_entity e ON e.entity_id=o.entity_id
        JOIN dim_parameter p ON p.parameter_id=o.parameter_id
        LEFT JOIN bridge_hydro_scope_entity b ON b.entity_id=o.entity_id
        JOIN fact_provenance fp ON fp.canonical_fact_id=o.canonical_fact_id
        JOIN dim_source s ON s.source_id=fp.source_id
        LEFT JOIN dim_document d ON d.asset_id=fp.asset_id
        WHERE {SCOPE_CASE} = 'UNRESOLVED_SCOPE'
        ORDER BY source, e.canonical_name, o.observation_date, p.parameter_name
        """,
    )


def _region(row: dict[str, Any]) -> str:
    metadata = row.get("fact_metadata") or {}
    entity_metadata = row.get("entity_metadata") or {}
    document = row.get("document_row") or {}
    document_metadata = document.get("metadata") or {}
    evidence_values: list[Any] = []

    def collect(value: Any) -> None:
        if isinstance(value, dict):
            for key, nested in value.items():
                if key in {
                    "region", "region_hint", "region_key", "source_region",
                    "source_page_url", "resource_label", "original_filename",
                } and nested:
                    evidence_values.append(nested)
                collect(nested)
        elif isinstance(value, list):
            for nested in value:
                collect(nested)

    collect(document)
    values = [
        metadata.get("region"), metadata.get("region_hint"), metadata.get("source_region"),
        entity_metadata.get("region"), entity_metadata.get("region_hint"),
        metadata.get("source_locator"), metadata.get("locator"),
        document.get("region_hint"), document_metadata.get("region_hint"),
        document_metadata.get("region"), document_metadata.get("source_region"),
        row.get("canonical_name"), metadata.get("source_entity_raw"),
        *evidence_values,
    ]
    return " | ".join(str(value) for value in values if value)


def _fact_signature(row: dict[str, Any]) -> tuple[Any, ...]:
    value_json = row.get("value_json")
    if isinstance(value_json, (dict, list)):
        value_json = json.dumps(value_json, ensure_ascii=False, sort_keys=True)
    return (
        row.get("asset_id"), row.get("parameter_name"), row.get("observation_date"),
        row.get("value_numeric"), row.get("value_text"), value_json, row.get("unit"),
    )


def _basin_signatures(connection) -> set[tuple[Any, ...]]:
    rows = _dict_rows(
        connection,
        """
        SELECT fp.asset_id, p.parameter_name, o.observation_date, o.value_numeric,
               o.value_text, o.value_json, o.unit
        FROM fact_observation o
        JOIN bridge_hydro_scope_entity b ON b.entity_id=o.entity_id
        JOIN dim_parameter p ON p.parameter_id=o.parameter_id
        JOIN fact_provenance fp ON fp.canonical_fact_id=o.canonical_fact_id
        """,
    )
    return {_fact_signature(row) for row in rows}


def _classify(rows: list[dict[str, Any]], basin_signatures: set[tuple[Any, ...]]) -> dict[str, Any]:
    by_entity: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        by_entity.setdefault(str(row["entity_id"]), []).append(row)

    entity_out: dict[str, str] = {}
    fact_direct: dict[str, str] = {}
    fact_context: dict[str, tuple[str, str]] = {}
    fact_unresolved: dict[str, str] = {}
    unresolved_reasons: Counter[str] = Counter()
    unresolved_seen: set[str] = set()
    for entity_id, entity_rows in by_entity.items():
        metadata = entity_rows[0].get("entity_metadata") or {}
        if metadata.get("human_graph_hidden") or metadata.get("dwh_only"):
            entity_out[entity_id] = "CANONICAL_HUMAN_GRAPH_HIDDEN"
            continue
        if entity_rows and all(_fact_signature(row) in basin_signatures for row in entity_rows):
            entity_out[entity_id] = "SUPERSEDED_BY_BASIN_CANONICAL_FACT"
            continue

        for row in entity_rows:
            region = _region(row)
            folded = region.casefold()
            fact_id = str(row["canonical_fact_id"])
            source = str(row.get("source") or "")
            if source in {"data.egov.kz", "korem", "gem-hydropower"}:
                fact_context[fact_id] = ("NATIONAL_CONTEXT", "NO_BASIN_ENTITY_OR_LOCATION_EVIDENCE")
                continue
            if source == "iha-outlook-2025":
                fact_context[fact_id] = ("GLOBAL_CONTEXT", "GLOBAL_RESEARCH_REFERENCE")
                continue
            if source == "kazhydromet" and any(token in folded for token in (
                "almaty", "алмат", "jetisu", "zhetysu", "жетісу", "жетысу",
            )):
                fact_direct[fact_id] = "EXPLICIT_FULL_TARGET_REGION"
            elif source == "kazhydromet" and any(token in folded for token in (
                "jambyl", "zhambyl", "жамбыл",
            )):
                district = normalize_jambyl_district(region)
                if district in TARGET_JAMBYL_DISTRICTS:
                    fact_direct[fact_id] = f"EXPLICIT_ALLOWED_JAMBYL_DISTRICT:{district}"
                else:
                    fact_unresolved[fact_id] = "JAMBYL_PARTIAL_REGION_WITHOUT_ALLOWED_DISTRICT_EVIDENCE"
                    if fact_id not in unresolved_seen:
                        unresolved_reasons["JAMBYL_PARTIAL_REGION_WITHOUT_ALLOWED_DISTRICT_EVIDENCE"] += 1
                        unresolved_seen.add(fact_id)
            else:
                fact_unresolved[fact_id] = f"NO_BASIN_LINK_OR_EXPLICIT_REGION:{source or 'unknown'}"
                if fact_id not in unresolved_seen:
                    unresolved_reasons[f"NO_BASIN_LINK_OR_EXPLICIT_REGION:{source or 'unknown'}"] += 1
                    unresolved_seen.add(fact_id)

    return {
        "entity_out": entity_out,
        "fact_direct": fact_direct,
        "fact_context": fact_context,
        "fact_unresolved": fact_unresolved,
        "unresolved_reasons": dict(sorted(unresolved_reasons.items())),
        "out_fact_count": len({
            str(row["canonical_fact_id"])
            for entity_id in entity_out for row in by_entity[entity_id]
        }),
    }


def _apply(connection, plan: dict[str, Any]) -> None:
    for entity_id, reason in plan["entity_out"].items():
        connection.execute(
            text("""
                UPDATE dim_entity SET metadata = COALESCE(metadata,'{}'::jsonb) ||
                  jsonb_build_object('scope_status','OUT_OF_SCOPE','scope_reason',CAST(:reason AS text))
                WHERE entity_id=:entity_id
            """),
            {"entity_id": entity_id, "reason": reason},
        )
    for fact_id, reason in plan["fact_direct"].items():
        connection.execute(
            text("""
                UPDATE fact_observation SET canonical_metadata =
                  COALESCE(canonical_metadata,'{}'::jsonb) ||
                  jsonb_build_object('scope_status','BASIN_DIRECT','scope_reason',CAST(:reason AS text))
                WHERE canonical_fact_id=:fact_id
            """),
            {"fact_id": fact_id, "reason": reason},
        )
    for fact_id, (status, reason) in plan["fact_context"].items():
        connection.execute(
            text("""
                UPDATE fact_observation SET canonical_metadata =
                  COALESCE(canonical_metadata,'{}'::jsonb) ||
                  jsonb_build_object('scope_status',CAST(:status AS text),'scope_reason',CAST(:reason AS text))
                WHERE canonical_fact_id=:fact_id
            """),
            {"fact_id": fact_id, "status": status, "reason": reason},
        )
    for fact_id, reason in plan["fact_unresolved"].items():
        connection.execute(
            text("""
                UPDATE fact_observation SET canonical_metadata =
                  COALESCE(canonical_metadata,'{}'::jsonb) ||
                  jsonb_build_object('scope_reason',CAST(:reason AS text))
                WHERE canonical_fact_id=:fact_id
            """),
            {"fact_id": fact_id, "reason": reason},
        )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    with engine().begin() as connection:
        before = _scope_counts(connection)
        unresolved = _unresolved_rows(connection)
        plan = _classify(unresolved, _basin_signatures(connection))
        if args.apply:
            _apply(connection, plan)
        after = _scope_counts(connection)
        cumulative = _cumulative_transition_counts(connection)
        korem = [row for row in unresolved if "korem" in str(row.get("source") or "")]

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "applied": args.apply,
        "policy": {
            "deletes": False,
            "application_projection_changed": False,
            "basin_direct": "fact-level only; does not add legacy/corrupt entities to the application bridge",
            "jambyl": "requires explicit allowed district evidence",
        },
        "historical_baseline": {
            "original_unresolved_reported_before_station_and_alias_repair": 22113,
            "phase3_database_before": 13334,
            "note": "The database baseline includes 69 data.egov, 7 IHA and 1 GEM context facts that an older Source Registry projection had already displayed as context.",
        },
        "before": before,
        "plan": {
            "out_of_scope_entities": len(plan["entity_out"]),
            "out_of_scope_facts": plan["out_fact_count"],
            "basin_direct_facts": len(plan["fact_direct"]),
            "context_facts": len(plan["fact_context"]),
            "unresolved_facts_with_reason": len(plan["fact_unresolved"]),
            "remaining_reasons": plan["unresolved_reasons"],
            "entity_reason_counts": dict(Counter(plan["entity_out"].values())),
        },
        "after": after,
        "cumulative_transitions": cumulative,
        "korem_unresolved": korem,
        "kazhydromet_unresolved_sample": [
            row for row in unresolved if row.get("source") == "kazhydromet"
        ][:50],
    }
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / "unresolved_scope_classification.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(json.dumps({"artifact": str(path), **payload["plan"], "after": after}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
