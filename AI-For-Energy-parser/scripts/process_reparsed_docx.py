"""Project repaired Kazhydromet DOCX assets with an explicit basin gate."""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

PARSER_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PARSER_ROOT))

from src.canonical.service import CanonicalizationService
from src.dwh.config import DWHConfig
from src.dwh.db import connect
from src.dwh.service import DWHService
from src.facts.service import CandidateFactService
from src.storage.catalog import AssetCatalog
from src.validation.service import ValidationService


AUDIT = PARSER_ROOT / "storage/orchestration/audit"


def _station_ids() -> set[str]:
    with connect(DWHConfig.from_env()) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT station_entity_id FROM dim_hydrological_station")
            return {str(row[0]) for row in cur.fetchall()}


def _explicit_basin_ids(canonical: CanonicalizationService) -> set[str]:
    allowed = _station_ids()
    for entity in canonical.registry.all():
        metadata = entity.metadata or {}
        if (
            str(metadata.get("scope_status") or "").upper() == "IN_SCOPE"
            and not metadata.get("reference_layer_only")
        ):
            allowed.add(entity.entity_id)
    return allowed


def main(*, canonical_only: bool = False) -> int:
    assets = [
        asset
        for asset in AssetCatalog().find_by_source("kazhydromet")
        if (asset.metadata or {}).get("format_repair")
        == "docx_previously_classified_as_zip"
        and asset.publication_date is not None
        and asset.publication_date.isoformat() >= "2024-01-01"
    ]
    facts_service = CandidateFactService()
    validation = ValidationService()
    canonical = CanonicalizationService()
    report = {
        "started_at": datetime.now(timezone.utc).isoformat(),
        "scope": "Ile-Balkhash Basin",
        "selection": "Kazhydromet DOCX repaired from ZIP format classification",
        "selected_assets": len(assets),
        "stages": Counter(),
        "errors": [],
        "assets": [],
    }
    loadable = []

    for index, asset in enumerate(assets, 1):
        item = {"asset_id": asset.asset_id, "date": asset.publication_date.isoformat()}
        try:
            if canonical_only:
                candidates = facts_service.store.load(asset.asset_id)
                validated_items = validation.store.load(asset.asset_id)
                validation_stats = {
                    "decisions": dict(Counter(item.decision for item in validated_items))
                }
            else:
                candidates = facts_service.build_asset(asset.asset_id)[0]
                _items, _outputs, validation_stats = validation.validate_asset(asset.asset_id)
            canonical_facts, _outputs, canonical_stats = canonical.build_asset(
                asset.asset_id,
                persist_registry=False,
            )
            allowed_ids = _explicit_basin_ids(canonical)
            scoped_facts = [fact for fact in canonical_facts if fact.entity_id in allowed_ids]
            excluded = len(canonical_facts) - len(scoped_facts)
            scoped_stats = {
                **canonical_stats,
                "pre_scope_canonical_facts": len(canonical_facts),
                "scope_filtered_out": excluded,
                "scope_contract": "explicit IBB entity identity only",
            }
            canonical.store.save_asset(asset.asset_id, scoped_facts, stats=scoped_stats)
            item.update({
                "status": "ok",
                "candidates": len(candidates),
                "validated": validation_stats.get("decisions", {}).get("VALIDATED", 0),
                "canonical_before_scope": len(canonical_facts),
                "canonical_basin": len(scoped_facts),
                "scope_filtered_out": excluded,
                "parameters": dict(Counter(f"{fact.domain}.{fact.parameter}" for fact in scoped_facts)),
            })
            report["stages"]["candidates"] += len(candidates)
            report["stages"]["validated"] += item["validated"]
            report["stages"]["canonical_before_scope"] += len(canonical_facts)
            report["stages"]["canonical_basin"] += len(scoped_facts)
            report["stages"]["scope_filtered_out"] += excluded
            loadable.append(asset.asset_id)
        except Exception as exc:
            item.update({"status": "failed", "error": f"{type(exc).__name__}: {exc}"})
            report["errors"].append(item.copy())
            report["stages"]["failed"] += 1
        report["assets"].append(item)
        if index % 10 == 0 or index == len(assets):
            print(f"DOCX projection {index}/{len(assets)} failed={report['stages']['failed']}", flush=True)

    canonical.registry.save()
    dwh = DWHService()
    indexed = {item["asset_id"]: item for item in report["assets"]}
    for index, asset_id in enumerate(loadable, 1):
        try:
            result = dwh.load_asset(asset_id)
            if result.status == "failed":
                raise RuntimeError(result.message)
            indexed[asset_id]["loaded_facts"] = result.loaded_facts
            indexed[asset_id]["loaded_provenance"] = result.loaded_provenance
            report["stages"]["loaded_facts"] += result.loaded_facts
            report["stages"]["loaded_provenance"] += result.loaded_provenance
        except Exception as exc:
            indexed[asset_id]["status"] = "failed"
            indexed[asset_id]["error"] = f"{type(exc).__name__}: {exc}"
            report["errors"].append(indexed[asset_id].copy())
            report["stages"]["failed_loads"] += 1
        if index % 10 == 0 or index == len(loadable):
            print(f"DOCX DWH load {index}/{len(loadable)} failed={report['stages']['failed_loads']}", flush=True)

    report["stages"] = dict(report["stages"])
    report["finished_at"] = datetime.now(timezone.utc).isoformat()
    output = AUDIT / "kazhydromet_reparsed_docx_projection.json"
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({key: value for key, value in report.items() if key != "assets"}, ensure_ascii=False, indent=2))
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--canonical-only", action="store_true")
    args = parser.parse_args()
    raise SystemExit(main(canonical_only=args.canonical_only))
