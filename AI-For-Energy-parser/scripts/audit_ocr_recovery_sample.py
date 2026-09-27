"""Run a bounded, deterministic OCR recovery study; never load OCR directly."""
from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

PARSER_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PARSER_ROOT))

from src.facts.service import CandidateFactService
from src.canonical.service import CanonicalizationService
from src.dwh.config import DWHConfig
from src.dwh.db import connect
from src.dwh.service import DWHService
from src.ocr.service import OCRService
from src.validation.service import ValidationService

AUDIT = PARSER_ROOT / "storage/orchestration/audit"
HYDRO_PARAMETERS = {
    "water_level", "water_level_change", "critical_level", "discharge", "water_state",
    "inflow", "release", "normal_level", "normal_volume", "actual_level", "actual_volume",
}


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _sample_assets(rows: list[dict]) -> list[dict]:
    grouped: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        if row.get("partial_category") == "PARTIAL_OCR":
            grouped[str(row.get("document_type") or "unknown")].append(row)
    selected: dict[str, dict] = {}
    for group in grouped.values():
        ordered = sorted(group, key=lambda row: (row.get("date") or "", row["asset_id"]))
        for index in {0, len(ordered) // 2, len(ordered) - 1}:
            selected[ordered[index]["asset_id"]] = ordered[index]
    jpeg = next(
        (row for row in rows if row.get("partial_category") == "PARTIAL_OCR" and row.get("format") == "jpeg"),
        None,
    )
    if jpeg:
        selected[jpeg["asset_id"]] = jpeg
    return sorted(selected.values(), key=lambda row: (row.get("date") or "", row["asset_id"]))


def main() -> int:
    partial = _load(AUDIT / "kazhydromet_partial_recovery.json")
    sample = _sample_assets(partial.get("assets") or [])
    asset_ids = [row["asset_id"] for row in sample]
    ocr_results = OCRService().process_assets(
        asset_ids,
        languages=["rus", "eng"],
        dpi=300,
        only_if_needed=True,
    )
    facts_service = CandidateFactService()
    validation = ValidationService()
    canonical = CanonicalizationService()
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
    results = []
    totals = Counter()
    loadable = []
    for source_row in sample:
        asset_id = source_row["asset_id"]
        item = {**source_row, "ocr": next(row for row in ocr_results if row["asset_id"] == asset_id)}
        try:
            candidates = facts_service.build_asset(asset_id)[0]
            validated_items, _outputs, validation_stats = validation.validate_asset(asset_id)
            hydro = [
                row for row in candidates
                if row.parameter in HYDRO_PARAMETERS and row.domain in {"hydrology", "reservoir"}
            ]
            complete = [
                row for row in hydro
                if row.entity_raw and row.observation_date and row.value is not None
                and (row.unit or row.parameter == "water_state") and row.evidence
            ]
            valid_hydro = [
                row for row in validated_items
                if row.decision == "VALIDATED"
                and row.candidate.parameter in HYDRO_PARAMETERS
                and row.candidate.domain in {"hydrology", "reservoir"}
            ]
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
                    "ocr_recovery_sample": True,
                },
            )
            item.update({
                "status": "ok",
                "candidate_facts": len(candidates),
                "hydrology_candidates": len(hydro),
                "complete_hydrology_candidates": len(complete),
                "validated_hydrology_facts": len(valid_hydro),
                "review_hydrology_facts": len(hydro) - len(valid_hydro),
                "stations": sorted({str(row.entity_raw) for row in hydro if row.entity_raw}),
                "parameters": dict(Counter(row.parameter for row in hydro)),
                "units": dict(Counter(str(row.unit) for row in hydro)),
                "dates": sorted({row.observation_date.isoformat() for row in hydro if row.observation_date}),
                "all_have_source_locator": all(bool(row.evidence) for row in hydro),
                "validation": validation_stats,
                "canonical_before_scope": len(canonical_facts),
                "canonical_basin": len(scoped_facts),
                "scope_filtered_out": len(canonical_facts) - len(scoped_facts),
            })
            totals["assets_ok"] += 1
            totals["hydrology_candidates"] += len(hydro)
            totals["complete_hydrology_candidates"] += len(complete)
            totals["validated_hydrology_facts"] += len(valid_hydro)
            totals["review_hydrology_facts"] += len(hydro) - len(valid_hydro)
            totals["canonical_before_scope"] += len(canonical_facts)
            totals["canonical_basin"] += len(scoped_facts)
            totals["scope_filtered_out"] += len(canonical_facts) - len(scoped_facts)
            loadable.append(asset_id)
        except Exception as exc:
            item.update({"status": "failed", "error": f"{type(exc).__name__}: {exc}"})
            totals["assets_failed"] += 1
        results.append(item)

    canonical.registry.save()
    dwh = DWHService()
    indexed = {row["asset_id"]: row for row in results}
    for asset_id in loadable:
        loaded = dwh.load_asset(asset_id)
        if loaded.status == "failed":
            indexed[asset_id]["status"] = "failed"
            indexed[asset_id]["error"] = loaded.message
            totals["assets_failed"] += 1
        else:
            indexed[asset_id]["loaded_facts"] = loaded.loaded_facts
            indexed[asset_id]["loaded_provenance"] = loaded.loaded_provenance
            totals["loaded_facts"] += loaded.loaded_facts
            totals["loaded_provenance"] += loaded.loaded_provenance

    projection_allowed = bool(
        totals["validated_hydrology_facts"] > 0
        and totals["review_hydrology_facts"] == 0
        and totals["assets_failed"] == 0
    )
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "scope": "Ile-Balkhash Basin",
        "selection": "earliest/middle/latest OCR partial per document type plus image format",
        "sample_assets": len(sample),
        "totals": dict(totals),
        "projection_allowed": projection_allowed,
        "decision": (
            "DETERMINISTIC_OCR_ROWS_ELIGIBLE_FOR_SCOPED_PROJECTION"
            if projection_allowed
            else "OCR_EVIDENCE_REMAINS_REVIEW_ONLY"
        ),
        "assets": results,
    }
    (AUDIT / "kazhydromet_ocr_recovery_sample.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    lines = [
        "# Kazhydromet OCR recovery sample", "",
        f"Sample assets: {len(sample)}", f"Decision: {payload['decision']}", "",
        "| Asset | Date | Type | Format | OCR | Hydro candidates | Complete | Validated | Review | Stations |",
        "|---|---|---|---|---|---:|---:|---:|---:|---|",
    ]
    for row in results:
        lines.append(
            f"| {row['asset_id']} | {row.get('date')} | {row.get('document_type')} | {row.get('format')} | "
            f"{row.get('ocr', {}).get('status')} | {row.get('hydrology_candidates', 0)} | "
            f"{row.get('complete_hydrology_candidates', 0)} | {row.get('validated_hydrology_facts', 0)} | "
            f"{row.get('review_hydrology_facts', 0)} | {', '.join(row.get('stations') or [])} |"
        )
    (AUDIT / "kazhydromet_ocr_recovery_sample.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in payload.items() if key != "assets"}, ensure_ascii=False, indent=2))
    return 1 if totals["assets_failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
