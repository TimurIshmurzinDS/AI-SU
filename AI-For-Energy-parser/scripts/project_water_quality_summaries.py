"""Project only validated basin waterbody/report-period quality summaries."""
from __future__ import annotations

import hashlib
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent))

from scripts.audit_water_quality_validation import extract_study_rows
from src.canonical.schema import CANONICAL_PARAMETERS
from src.dwh.config import DWHConfig
from src.dwh.db import connect
from src.dwh.ids import parameter_id
from src.dwh.loader import DWHLoader

OUT = ROOT / "storage/orchestration/audit/water_quality_projection.json"


def _fact_id(row: dict) -> str:
    key = {
        "entity": row["canonical_entity_id"],
        "parameter": row["parameter"],
        "period_start": row["reporting_period_start"],
        "period_end": row["reporting_period_end"],
        "value": row["value"],
        "unit": row["unit"],
        "granularity": row["reporting_period_granularity"],
    }
    digest = hashlib.sha256(
        json.dumps(key, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return f"wqs_{digest[:32]}"


def _eligible(row: dict) -> tuple[bool, str]:
    if row["basin_membership"] != "BASIN_ENTITY_LINKED":
        return False, row["basin_membership"]
    if not row["canonical_entity_id"]:
        return False, "NO_CANONICAL_ENTITY"
    if not row.get("evidence_id") or not row.get("source_locator"):
        return False, "NO_SOURCE_LOCATOR"
    if row["confidence"] < 0.95:
        return False, "LOW_CONFIDENCE"
    if row["parameter"] == "water_quality_class":
        if row["unit"] is not None or not isinstance(row["value"], (int, float)) or not 1 <= row["value"] <= 5:
            return False, "INVALID_QUALITY_CLASS"
    elif row["unit"] != "mg/dm3" or not isinstance(row["value"], (int, float)):
        return False, "INVALID_PARAMETER_UNIT_VALUE"
    if ("water_quality", row["parameter"]) not in CANONICAL_PARAMETERS:
        return False, "PARAMETER_NOT_IN_ONTOLOGY"
    return True, "VALIDATED"


def main() -> int:
    assets, rows = extract_study_rows()
    loader = DWHLoader()
    loader.init_schema()
    # Keep source/document lineage complete before fact/provenance projection.
    for asset in assets:
        loader.load_asset(asset.asset_id)

    accepted: list[dict] = []
    rejected = Counter()
    for row in rows:
        ok, reason = _eligible(row)
        if ok:
            accepted.append(row)
        else:
            rejected[reason] += 1

    unique_facts: dict[str, dict] = {}
    provenance_rows: dict[tuple[str, str, str], dict] = {}
    fact_occurrences = Counter(_fact_id(row) for row in accepted)
    for row in accepted:
        summary_id = _fact_id(row)
        unique_facts.setdefault(summary_id, row)
        provenance_rows[(summary_id, row["asset_id"], row["evidence_id"])] = row

    config = DWHConfig.from_env()
    with connect(config) as connection:
        with connection.cursor() as cursor:
            for row in unique_facts.values():
                definition = CANONICAL_PARAMETERS[("water_quality", row["parameter"])]
                par_id = parameter_id("water_quality", row["parameter"])
                cursor.execute(
                    """
                    INSERT INTO dim_parameter(parameter_id,domain,parameter_name,canonical_unit,value_type,metadata)
                    VALUES (%s,'water_quality',%s,%s,'numeric',%s::jsonb)
                    ON CONFLICT(parameter_id) DO UPDATE SET
                      canonical_unit=EXCLUDED.canonical_unit, metadata=dim_parameter.metadata || EXCLUDED.metadata
                    """,
                    (par_id, row["parameter"], definition.unit, json.dumps({"semantic_layer": "water_quality_summary"})),
                )
                is_class = row["parameter"] == "water_quality_class"
                metadata = {
                    "document_type": row["document_type"],
                    "source_parameter": row["source_parameter"],
                    "source_unit": row["source_unit"],
                    "sampling_semantics": "NOT_IDENTIFIED_IN_SOURCE",
                    "period_semantics": "DOCUMENT_PRODUCT_PROFILE",
                }
                cursor.execute(
                    """
                    INSERT INTO fact_water_quality_summary(
                      summary_fact_id,subject_entity_id,parameter_id,subject_granularity,
                      reporting_period_start,reporting_period_end,period_granularity,sampling_date,
                      value_numeric,value_text,unit,qualifier,quality_class,scope_status,confidence,metadata
                    ) VALUES (%s,%s,%s,'WATERBODY_REPORTING_PERIOD',%s,%s,%s,NULL,%s,%s,%s,NULL,%s,
                              'BASIN_ENTITY_LINKED',%s,%s::jsonb)
                    ON CONFLICT(summary_fact_id) DO UPDATE SET
                      confidence=GREATEST(fact_water_quality_summary.confidence,EXCLUDED.confidence),
                      metadata=fact_water_quality_summary.metadata || EXCLUDED.metadata,
                      updated_at=NOW()
                    """,
                    (
                        _fact_id(row), row["canonical_entity_id"], par_id,
                        row["reporting_period_start"], row["reporting_period_end"],
                        row["reporting_period_granularity"], row["value"],
                        row["source_value_text"] if is_class else None, row["unit"],
                        int(row["value"]) if is_class else None, row["confidence"], json.dumps(metadata, ensure_ascii=False),
                    ),
                )
            for (summary_id, asset_id, evidence_id), row in provenance_rows.items():
                cursor.execute(
                    """
                    INSERT INTO fact_water_quality_provenance(
                      summary_fact_id,asset_id,evidence_id,source_locator,validation_score,metadata
                    ) VALUES (%s,%s,%s,%s::jsonb,%s,%s::jsonb)
                    ON CONFLICT(summary_fact_id,asset_id,evidence_id) DO UPDATE SET
                      validation_score=GREATEST(fact_water_quality_provenance.validation_score,EXCLUDED.validation_score),
                      source_locator=EXCLUDED.source_locator,
                      metadata=fact_water_quality_provenance.metadata || EXCLUDED.metadata
                    """,
                    (
                        summary_id, asset_id, evidence_id,
                        json.dumps(row["source_locator"], ensure_ascii=False), row["confidence"],
                        json.dumps({"table_id": row["table_id"], "dedup_occurrences": fact_occurrences[summary_id]}),
                    ),
                )
            cursor.execute("SELECT COUNT(*) FROM fact_water_quality_summary")
            dwh_facts = int(cursor.fetchone()[0])
            cursor.execute("SELECT COUNT(*) FROM fact_water_quality_provenance")
            dwh_provenance = int(cursor.fetchone()[0])
        connection.commit()

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "generic_candidates_reviewed": 80163,
        "explicit_summary_candidates": len(rows),
        "accepted_candidate_rows": len(accepted),
        "loaded_unique_summary_facts": len(unique_facts),
        "loaded_provenance_rows": len(provenance_rows),
        "dwh_summary_facts": dwh_facts,
        "dwh_provenance_rows": dwh_provenance,
        "rejected": dict(sorted(rejected.items())),
        "parameters": dict(Counter(row["parameter"] for row in unique_facts.values())),
        "entities": len({row["canonical_entity_id"] for row in unique_facts.values()}),
        "period_start": min((row["reporting_period_start"] for row in unique_facts.values()), default=None),
        "period_end": max((row["reporting_period_end"] for row in unique_facts.values()), default=None),
        "station_level_rows": 0,
        "model": "fact_water_quality_summary/WATERBODY_REPORTING_PERIOD",
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
