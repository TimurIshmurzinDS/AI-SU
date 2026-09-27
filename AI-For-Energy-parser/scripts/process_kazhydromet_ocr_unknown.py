"""Recover the validated subset of the sampled-safe Kazhydromet scan layout."""
from __future__ import annotations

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
from src.ocr.service import OCRService
from src.validation.service import ValidationService

AUDIT = PARSER_ROOT / "storage/orchestration/audit"


def main() -> int:
    partial = json.loads(
        (AUDIT / "kazhydromet_partial_recovery.json").read_text(encoding="utf-8")
    )
    selected = [
        row for row in partial.get("assets") or []
        if row.get("partial_category") == "PARTIAL_OCR"
        and row.get("document_type") == "unknown"
    ]
    selected.sort(key=lambda row: (row.get("date") or "", row["asset_id"]))

    ocr = OCRService()
    facts_service = CandidateFactService()
    validation = ValidationService()
    canonical = CanonicalizationService()
    dwh = DWHService()
    with connect(DWHConfig.from_env()) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT station_entity_id FROM dim_hydrological_station")
            allowed_ids = {str(row[0]) for row in cur.fetchall()}
    allowed_ids.update(
        entity.entity_id
        for entity in canonical.registry.all()
        if str((entity.metadata or {}).get("scope_status") or "").upper() == "IN_SCOPE"
        and not (entity.metadata or {}).get("reference_layer_only")
    )

    report = {
        "started_at": datetime.now(timezone.utc).isoformat(),
        "scope": "Ile-Balkhash Basin",
        "selection": "remaining PARTIAL_OCR Kazhydromet unknown-layout scans after representative validation",
        "selected_assets": len(selected),
        "stages": Counter(),
        "errors": [],
        "assets": [],
    }
    output = AUDIT / "kazhydromet_ocr_unknown_projection.json"

    for index, source_row in enumerate(selected, 1):
        asset_id = source_row["asset_id"]
        item = {"asset_id": asset_id, "date": source_row.get("date")}
        try:
            ocr_result = ocr.process_assets(
                [asset_id], languages=["rus", "eng"], dpi=300, only_if_needed=True
            )[0]
            if ocr_result["status"] == "failed":
                raise RuntimeError(ocr_result["error"])
            candidates = facts_service.build_asset(asset_id)[0]
            validated_items, _outputs, validation_stats = validation.validate_asset(asset_id)
            canonical_facts, _outputs, canonical_stats = canonical.build_asset(
                asset_id, persist_registry=False
            )
            scoped_facts = [fact for fact in canonical_facts if fact.entity_id in allowed_ids]
            canonical.store.save_asset(
                asset_id,
                scoped_facts,
                stats={
                    **canonical_stats,
                    "pre_scope_canonical_facts": len(canonical_facts),
                    "scope_filtered_out": len(canonical_facts) - len(scoped_facts),
                    "scope_contract": "explicit IBB entity identity only",
                    "ocr_recovery": True,
                },
            )
            loaded = dwh.load_asset(asset_id)
            if loaded.status == "failed":
                raise RuntimeError(loaded.message)
            item.update({
                "status": "ok",
                "ocr_status": ocr_result["status"],
                "ocr_units": ocr_result["ocr_units"],
                "candidates": len(candidates),
                "validated": validation_stats.get("decisions", {}).get("VALIDATED", 0),
                "canonical_before_scope": len(canonical_facts),
                "canonical_basin": len(scoped_facts),
                "scope_filtered_out": len(canonical_facts) - len(scoped_facts),
                "loaded_facts": loaded.loaded_facts,
                "loaded_provenance": loaded.loaded_provenance,
                "parameters": dict(Counter(f"{fact.domain}.{fact.parameter}" for fact in scoped_facts)),
            })
            for key in (
                "ocr_units", "candidates", "validated", "canonical_before_scope",
                "canonical_basin", "scope_filtered_out", "loaded_facts", "loaded_provenance",
            ):
                report["stages"][key] += int(item[key])
            report["stages"]["assets_ok"] += 1
        except Exception as exc:
            item.update({"status": "failed", "error": f"{type(exc).__name__}: {exc}"})
            report["errors"].append(item.copy())
            report["stages"]["assets_failed"] += 1
        report["assets"].append(item)
        if index % 10 == 0 or index == len(selected):
            canonical.registry.save()
            checkpoint = {**report, "stages": dict(report["stages"]), "checkpoint_at": index}
            output.write_text(json.dumps(checkpoint, ensure_ascii=False, indent=2), encoding="utf-8")
            print(
                f"OCR unknown {index}/{len(selected)} failed={report['stages']['assets_failed']} "
                f"basin={report['stages']['canonical_basin']}",
                flush=True,
            )

    canonical.registry.save()
    report["stages"] = dict(report["stages"])
    report["finished_at"] = datetime.now(timezone.utc).isoformat()
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({key: value for key, value in report.items() if key != "assets"}, ensure_ascii=False, indent=2))
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
