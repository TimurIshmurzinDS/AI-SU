"""Deterministic validation study for Kazhydromet surface-water summaries."""
from __future__ import annotations

import json
import sys
import calendar
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.canonical.entity_registry import EntityRegistry, _identity_name_key
from src.extraction.evidence_store import EvidenceStore
from src.facts.kazhydromet_water_quality_extractor import KazhydrometWaterQualityExtractor
from src.storage.catalog import AssetCatalog

OUT = ROOT / "storage/orchestration/audit"
START = date(2024, 1, 1)
SAMPLE_SIZE = 120


def _reporting_period(product: str, publication_date: date) -> tuple[date, date, str] | None:
    """Return only period semantics explicitly encoded by a product profile."""
    if product.endswith("_monthly"):
        last = calendar.monthrange(publication_date.year, publication_date.month)[1]
        return publication_date.replace(day=1), publication_date.replace(day=last), "MONTH"
    if product.endswith("_quarterly"):
        start_month = ((publication_date.month - 1) // 3) * 3 + 1
        end_month = start_month + 2
        last = calendar.monthrange(publication_date.year, end_month)[1]
        return date(publication_date.year, start_month, 1), date(publication_date.year, end_month, last), "QUARTER"
    return None


def _product(asset) -> str:
    discovery = asset.metadata.get("discovery_metadata") or {}
    return str(discovery.get("kazhydromet_product") or asset.metadata.get("kazhydromet_product") or "")


def _profile(asset) -> str:
    discovery = asset.metadata.get("discovery_metadata") or {}
    return str(discovery.get("source_profile") or asset.source_name or "").casefold()


def _canonical_match(registry: EntityRegistry, fact) -> tuple[str | None, str]:
    key = (fact.entity_type, _identity_name_key(fact.entity_type, fact.entity_raw))
    ids = registry.global_name_lookup.get(key, set())
    in_scope = [entity_id for entity_id in ids if registry.entities[entity_id].metadata.get("scope_status") == "IN_SCOPE"]
    if len(in_scope) == 1:
        return in_scope[0], "BASIN_ENTITY_LINKED"
    if len(ids) == 1 and registry.entities[next(iter(ids))].metadata.get("scope_status") == "OUT_OF_SCOPE":
        return next(iter(ids)), "OUTSIDE_BASIN"
    return None, "UNRESOLVED_SCOPE"


def _stratified(rows: list[dict], size: int) -> list[dict]:
    selected: list[dict] = []
    seen: set[int] = set()
    strata = (
        lambda row: row["parameter"],
        lambda row: row["date"][:7],
        lambda row: row["entity_raw"],
        lambda row: (row["asset_id"], row["table_id"]),
    )
    for key_fn in strata:
        groups: dict[object, list[int]] = defaultdict(list)
        for index, row in enumerate(rows):
            groups[key_fn(row)].append(index)
        for key in sorted(groups, key=str):
            index = next((candidate for candidate in groups[key] if candidate not in seen), None)
            if index is not None:
                selected.append(rows[index])
                seen.add(index)
            if len(selected) >= size:
                return selected
    for index, row in enumerate(rows):
        if index not in seen:
            selected.append(row)
        if len(selected) >= size:
            break
    return selected


def extract_study_rows() -> tuple[list, list[dict]]:
    assets = []
    seen_sha = set()
    for asset in AssetCatalog().iter_assets():
        if _profile(asset) != "kazhydromet" or not asset.publication_date or asset.publication_date < START:
            continue
        if not _product(asset).startswith("surface_water_quality_"):
            continue
        if "zhambyl" in str(asset.region_hint or "").casefold() or not asset.sha256 or asset.sha256 in seen_sha:
            continue
        seen_sha.add(asset.sha256)
        assets.append(asset)

    extractor = KazhydrometWaterQualityExtractor()
    evidence = EvidenceStore()
    registry = EntityRegistry()
    extracted = []
    for asset in sorted(assets, key=lambda item: (item.publication_date, item.asset_id)):
        for fact in extractor.extract(asset, evidence.load(asset.asset_id)):
            if not fact.observation_date:
                continue
            period = _reporting_period(_product(asset), fact.observation_date)
            if period is None:
                continue
            period_start, period_end, period_granularity = period
            entity_id, scope = _canonical_match(registry, fact)
            locator = fact.evidence[0].locator if fact.evidence else None
            extracted.append({
                "asset_id": asset.asset_id,
                "date": fact.observation_date.isoformat() if fact.observation_date else None,
                "document_type": _product(asset),
                "entity_raw": fact.entity_raw,
                "entity_type": fact.entity_type,
                "station_identity": None,
                "subject_granularity": "WATERBODY_REPORTING_PERIOD",
                "canonical_entity_id": entity_id,
                "basin_membership": scope,
                "source_parameter": fact.metadata.get("analyte_raw") or "water quality class",
                "parameter": fact.parameter,
                "value": fact.value,
                "unit": fact.unit,
                "source_unit": fact.metadata.get("source_unit"),
                "qualifier": None,
                "limit_or_standard": None,
                "confidence": fact.confidence,
                "reporting_period_start": period_start.isoformat(),
                "reporting_period_end": period_end.isoformat(),
                "reporting_period_granularity": period_granularity,
                "table_id": fact.metadata.get("table_id"),
                "source_locator": locator.model_dump(mode="json") if locator else None,
                "evidence_id": fact.evidence[0].evidence_id if fact.evidence else None,
                "source_value_text": fact.value_text,
            })

    return assets, extracted


def build() -> dict:
    assets, extracted = extract_study_rows()

    keys = [
        (row["canonical_entity_id"] or row["entity_raw"].casefold(), row["parameter"], row["date"], row["value"], row["unit"])
        for row in extracted
    ]
    key_counts = Counter(keys)
    for row, key in zip(extracted, keys):
        row["duplicate_key_occurrences"] = key_counts[key]
        unit_ok = (row["parameter"] == "water_quality_class" and row["unit"] is None) or (
            row["parameter"] != "water_quality_class" and row["unit"] == "mg/dm3"
        )
        row["assertions"] = {
            "subject_semantics_valid": row["subject_granularity"] == "WATERBODY_REPORTING_PERIOD",
            "canonical_mapping": row["canonical_entity_id"] is not None,
            "date_present": row["date"] is not None,
            "reporting_period_present": bool(row["reporting_period_start"] and row["reporting_period_end"]),
            "parameter_mapped": bool(row["parameter"]),
            "unit_semantics_valid": unit_ok,
            "numeric_value": isinstance(row["value"], (int, float)),
            "source_locator_present": row["source_locator"] is not None,
            "duplicate_free": row["duplicate_key_occurrences"] == 1,
            "basin_proven": row["basin_membership"] == "BASIN_ENTITY_LINKED",
            "confidence_threshold": row["confidence"] >= 0.95,
        }

    sample = _stratified(extracted, SAMPLE_SIZE)
    scope_counts = Counter(row["basin_membership"] for row in extracted)
    parameter_counts = Counter(row["parameter"] for row in extracted)
    product_counts = Counter(row["document_type"] for row in extracted)
    month_counts = Counter(row["date"][:7] for row in extracted)
    entity_counts = Counter(row["entity_raw"] for row in extracted)
    source_unit_counts = Counter(str(row["source_unit"] or "<not printed>") for row in extracted)
    assertion_pass = {
        name: sum(bool(row["assertions"].get(name)) for row in sample)
        for name in sorted({name for row in sample for name in row["assertions"]})
    }
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "window_start": START.isoformat(),
        "unique_documents": len(assets),
        "extracted_explicit_summary_facts": len(extracted),
        "sample_size": len(sample),
        "sample_contract": "stratified across parameter, month, entity, document and table",
        "parameter_counts": dict(parameter_counts),
        "document_type_counts": dict(product_counts),
        "month_count": len(month_counts),
        "entity_count": len(entity_counts),
        "source_unit_counts": dict(source_unit_counts),
        "sample_assertion_pass_counts": assertion_pass,
        "scope_counts": dict(scope_counts),
        "duplicate_facts": sum(count - 1 for count in key_counts.values() if count > 1),
        "sample": sample,
        "verdict": {
            "mass_210k_projection": "REJECTED_GENERIC_MIXED_TABLE_CANDIDATES",
            "explicit_summary_projection": "ALLOWED_FOR_DEDUPLICATED_BASIN_LINKED_ROWS_IN_SEPARATE_SUMMARY_MODEL",
            "station_level_water_quality": "BLOCKED_NO_STATION_OR_SAMPLING_POINT_IDENTITY",
            "reason": "The explicit tables support waterbody/report-period summaries, not station observations; unresolved/outside-basin rows and generic mixed-table candidates remain excluded.",
        },
    }


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    payload = build()
    (OUT / "water_quality_validation_study.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    md = [
        "# Water-quality validation study", "",
        f"Unique documents: {payload['unique_documents']}",
        f"Explicit summary facts: {payload['extracted_explicit_summary_facts']}",
        f"Stratified assertion sample: {payload['sample_size']}", "",
        "## Scope", "", "```json", json.dumps(payload["scope_counts"], ensure_ascii=False, indent=2), "```", "",
        "## Parameters", "", "```json", json.dumps(payload["parameter_counts"], ensure_ascii=False, indent=2), "```", "",
        "## Verdict", "", "```json", json.dumps(payload["verdict"], ensure_ascii=False, indent=2), "```", "",
    ]
    (OUT / "water_quality_validation_study.md").write_text("\n".join(md), encoding="utf-8")
    print(json.dumps({key: value for key, value in payload.items() if key != "sample"}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
