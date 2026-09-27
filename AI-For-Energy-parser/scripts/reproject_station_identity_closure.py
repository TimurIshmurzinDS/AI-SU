"""Reproject only 2024+ Kazhydromet assets affected by reviewed station aliases."""
from __future__ import annotations

import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

PARSER_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = PARSER_ROOT.parent
sys.path[:0] = [str(PARSER_ROOT), str(PROJECT_ROOT)]

from src.canonical.kazhydromet_entity_aliases import kazhydromet_entity_identity
from src.canonical.service import CanonicalizationService
from src.dwh.service import DWHService

AUDIT = PARSER_ROOT / "storage/orchestration/audit"


def selected_assets() -> list[dict]:
    inventory = json.loads(
        (AUDIT / "kazhydromet_2024_asset_inventory.json").read_text(encoding="utf-8")
    )
    selected = []
    for asset in inventory["assets"]:
        if asset.get("category") == "DUPLICATE":
            continue
        aliases = []
        for source_name in asset.get("stations_found") or []:
            target = kazhydromet_entity_identity(
                source_name="kazhydromet",
                entity_type="hydrological_station",
                name=source_name,
            )
            if target != source_name:
                aliases.append({"source_name": source_name, "target_name": target})
        if aliases:
            selected.append({
                "asset_id": asset["asset_id"],
                "date": asset.get("date"),
                "category": asset.get("category"),
                "reviewed_aliases": aliases,
            })
    return selected


def main() -> int:
    assets = selected_assets()
    canonical = CanonicalizationService()
    report = {
        "started_at": datetime.now(timezone.utc).isoformat(),
        "scope": "Ile-Balkhash Basin",
        "window_start": "2024-01-01",
        "selection": "exact reviewed Kazhydromet hydrological-station aliases",
        "selected_assets": len(assets),
        "stages": Counter(),
        "errors": [],
        "assets": [],
    }
    canonicalized = []
    for index, item in enumerate(assets, 1):
        asset_id = item["asset_id"]
        try:
            facts, _, stats = canonical.build_asset(asset_id, persist_registry=False)
            canonicalized.append(asset_id)
            result = {
                **item,
                "status": "ok",
                "canonical_facts": len(facts),
                "loaded_facts": 0,
                "loaded_provenance": 0,
                "created_entities": stats.get("created_entities", 0),
                "reused_entities": stats.get("reused_entities", 0),
            }
            report["stages"]["ok"] += 1
            report["stages"]["canonical_facts"] += len(facts)
        except Exception as exc:
            result = {**item, "status": "failed", "error": f"{type(exc).__name__}: {exc}"}
            report["stages"]["failed"] += 1
            report["errors"].append(result)
        report["assets"].append(result)
        if index % 25 == 0 or index == len(assets):
            print(f"station identity canonicalization {index}/{len(assets)} failed={report['stages']['failed']}", flush=True)
    # Persist the shared registry once; writing its multi-megabyte JSONL after
    # every asset made a bounded closure batch unnecessarily quadratic.
    canonical.registry.save()
    dwh = DWHService()
    asset_results = {item["asset_id"]: item for item in report["assets"]}
    for index, asset_id in enumerate(canonicalized, 1):
        try:
            loaded = dwh.load_asset(asset_id)
            if loaded.status == "failed":
                raise RuntimeError(loaded.message)
            asset_results[asset_id]["loaded_facts"] = loaded.loaded_facts
            asset_results[asset_id]["loaded_provenance"] = loaded.loaded_provenance
            report["stages"]["loaded_facts"] += loaded.loaded_facts
            report["stages"]["loaded_provenance"] += loaded.loaded_provenance
        except Exception as exc:
            asset_results[asset_id]["status"] = "failed"
            asset_results[asset_id]["error"] = f"{type(exc).__name__}: {exc}"
            report["errors"].append(asset_results[asset_id])
            report["stages"]["failed_loads"] += 1
        if index % 25 == 0 or index == len(canonicalized):
            print(f"station identity DWH load {index}/{len(canonicalized)} failed={report['stages']['failed_loads']}", flush=True)
    report["stages"] = dict(report["stages"])
    report["finished_at"] = datetime.now(timezone.utc).isoformat()
    output = AUDIT / "station_identity_reprojection.json"
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({key: value for key, value in report.items() if key not in {"assets"}}, ensure_ascii=False, indent=2))
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
