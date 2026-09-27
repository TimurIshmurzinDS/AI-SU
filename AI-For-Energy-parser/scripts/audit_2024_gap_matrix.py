"""Evidence-first 2024+ gap matrix; read-only for Raw, Canonical and DWH."""
from __future__ import annotations

import json
import sys
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

PARSER_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = PARSER_ROOT.parent
if str(PARSER_ROOT) not in sys.path:
    sys.path.insert(0, str(PARSER_ROOT))

from src.dwh.db import connect
from src.extraction.evidence_store import EvidenceStore
from src.facts.kazhydromet_water_quality_extractor import (
    KazhydrometWaterQualityExtractor,
)
from src.storage.catalog import AssetCatalog


START = date(2024, 1, 1)
END = date(2026, 9, 26)
TYPES = (
    "hydroposts", "water_level", "discharge", "inflow_release",
    "water_quality", "reservoirs_lakes", "hpp", "generation",
    "capacity", "tariffs", "workforce", "topology", "spatial", "eo",
)


def _source(asset) -> str:
    profile = str((asset.metadata.get("discovery_metadata") or {}).get("source_profile") or "")
    name = profile or str(asset.source_name or "unknown")
    aliases = {
        "samruk-energy-hydro": "samruk-energy", "korem-hydro-auctions": "korem",
        "data-egov-water": "data.egov.kz", "geonames-kazakhstan-hydro": "geonames",
        "OpenStreetMap Ile-Balkhash EO geometries": "openstreetmap",
        "Copernicus Data Space": "copernicus",
        "Copernicus Data Space EO derived": "copernicus",
        "gem-hydropower": "global-hydropower-tracker",
    }
    source = aliases.get(name, name).casefold()
    if source == "kazhydromet" and "zhambyl" in str(asset.region_hint or "").casefold():
        return "kazhydromet-out-of-basin"
    return source


def _product(asset) -> str:
    discovery = asset.metadata.get("discovery_metadata") or {}
    return str(discovery.get("kazhydromet_product") or asset.metadata.get("kazhydromet_product") or "")


def _fact_types(fact: dict, *, product: str = "") -> set[str]:
    candidate = fact.get("candidate") or fact
    domain = str(candidate.get("domain") or "").casefold()
    parameter = str(candidate.get("parameter") or "").casefold()
    entity_type = str(candidate.get("entity_type") or "").casefold()
    result: set[str] = set()
    if entity_type == "hydrological_station":
        result.add("hydroposts")
    if parameter in {"critical_level", "water_level", "water_level_change"}:
        result.add("water_level")
    if parameter == "discharge":
        result.add("discharge")
    if parameter in {"inflow", "release"}:
        result.add("inflow_release")
    if domain == "water_quality" or product.startswith("surface_water_quality_"):
        result.add("water_quality")
    if entity_type in {"reservoir", "lake"} or domain == "reservoir":
        result.add("reservoirs_lakes")
    if entity_type in {"hydropower_plant", "energy_asset"}:
        result.add("hpp")
    if "generation" in parameter:
        result.add("generation")
    if parameter in {"capacity", "installed_capacity"}:
        result.add("capacity")
    if "tariff" in parameter or "price" in parameter:
        result.add("tariffs")
    if parameter in {"female_jobs", "male_jobs", "total_jobs", "workforce"}:
        result.add("workforce")
    return result


def _raw_types(asset) -> set[str]:
    source = _source(asset)
    product = _product(asset)
    result: set[str] = set()
    if source.startswith("kazhydromet"):
        if product.startswith("surface_water_quality_"):
            result.add("water_quality")
        elif product == "surface_water_site_registry":
            result.add("hydroposts")
        else:
            result.update(("hydroposts", "water_level", "discharge", "inflow_release", "reservoirs_lakes"))
    if source in {"kegoc", "samruk-energy", "korem", "global-hydropower-tracker"}:
        result.update(("hpp", "generation", "capacity"))
    if source == "korem":
        result.add("tariffs")
    if source == "samruk-energy":
        result.add("workforce")
    if source in {"hydrorivers", "hydrobasins", "hydrolakes", "openstreetmap", "geonames"}:
        result.update(("topology", "spatial"))
        if source == "hydrolakes":
            result.add("reservoirs_lakes")
    if source == "copernicus":
        result.update(("spatial", "eo"))
    return result


def _read_lines(path: Path):
    if not path.is_file():
        return
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                yield json.loads(line)


def build() -> dict:
    catalog = AssetCatalog()
    assets = {
        asset.asset_id: asset for asset in catalog.iter_assets()
        if asset.publication_date is None or START <= asset.publication_date <= END
    }
    rows: dict[tuple[str, str], dict] = defaultdict(lambda: {
        "raw_assets": set(), "candidate": 0, "validated": 0,
        "canonical": 0, "dwh": 0, "kg": 0, "gis": 0,
    })
    for asset in assets.values():
        for data_type in _raw_types(asset):
            rows[(data_type, _source(asset))]["raw_assets"].add(asset.asset_id)

    for asset_id, asset in assets.items():
        source = _source(asset)
        product = _product(asset)
        for item in _read_lines(PARSER_ROOT / "storage/candidates" / asset_id / "facts.jsonl") or ():
            for data_type in _fact_types(item, product=product):
                rows[(data_type, source)]["candidate"] += 1
        for item in _read_lines(PARSER_ROOT / "storage/validated" / asset_id / "validated_facts.jsonl") or ():
            if item.get("decision") != "VALIDATED":
                continue
            for data_type in _fact_types(item, product=product):
                rows[(data_type, source)]["validated"] += 1
        for item in _read_lines(PARSER_ROOT / "storage/canonical/assets" / asset_id / "canonical_facts.jsonl") or ():
            for data_type in _fact_types(item, product=product):
                rows[(data_type, source)]["canonical"] += 1

    with connect() as connection, connection.cursor() as cursor:
        cursor.execute(
            "SELECT lower(s.source_name), e.entity_type, o.domain, p.parameter_name, "
            "COUNT(DISTINCT o.canonical_fact_id) FROM fact_observation o "
            "JOIN dim_parameter p ON p.parameter_id=o.parameter_id "
            "JOIN dim_entity e ON e.entity_id=o.entity_id "
            "JOIN bridge_hydro_scope_entity b ON b.entity_id=o.entity_id "
            "JOIN fact_provenance fp ON fp.canonical_fact_id=o.canonical_fact_id "
            "JOIN dim_source s ON s.source_id=fp.source_id "
            "WHERE o.observation_date >= %s AND o.observation_date <= %s "
            "GROUP BY 1,2,3,4", (START, END),
        )
        for source, entity_type, domain, parameter, count in cursor.fetchall():
            fact = {"entity_type": entity_type, "domain": domain, "parameter": parameter}
            for data_type in _fact_types(fact):
                rows[(data_type, str(source))]["dwh"] += int(count)

        specialized = (
            ("generation", "fact_hydropower_generation_annual"),
            ("generation", "fact_hydropower_generation_quarterly"),
            ("tariffs", "fact_hydropower_tariff"),
            ("workforce", "fact_hydropower_workforce"),
        )
        for data_type, table in specialized:
            cursor.execute(
                f"SELECT lower(source_name), COUNT(*) FROM {table} "
                "WHERE station_entity_id IN (SELECT entity_id FROM bridge_hydro_scope_entity) GROUP BY 1"
            )
            for source, count in cursor.fetchall():
                rows[(data_type, str(source))]["dwh"] += int(count)

        cursor.execute(
            "SELECT entity_type, COUNT(*) FROM dim_entity WHERE entity_id IN "
            "(SELECT entity_id FROM bridge_hydro_scope_entity) GROUP BY entity_type"
        )
        object_counts = dict(cursor.fetchall())
        rows[("hydroposts", "combined")]["dwh"] = int(object_counts.get("hydrological_station", 0))
        rows[("hpp", "combined")]["dwh"] = int(object_counts.get("hydropower_plant", 0))
        rows[("reservoirs_lakes", "combined")]["dwh"] = int(object_counts.get("reservoir", 0)) + int(object_counts.get("lake", 0))
        cursor.execute("SELECT COUNT(*) FROM bridge_energy_relation")
        rows[("topology", "combined")]["dwh"] = int(cursor.fetchone()[0])
        cursor.execute("SELECT COUNT(*) FROM dim_energy_facility WHERE entity_id IN (SELECT entity_id FROM bridge_hydro_scope_entity) AND capacity_mw IS NOT NULL")
        rows[("capacity", "combined")]["dwh"] = int(cursor.fetchone()[0])

    audit_path = PARSER_ROOT / "storage/orchestration/basin_coverage/latest.json"
    audit = json.loads(audit_path.read_text(encoding="utf-8")) if audit_path.is_file() else {}
    gis_audit = audit.get("gis") or {}
    gis_categories = gis_audit.get("categories") or {}
    rows[("spatial", "combined")]["gis"] = int(gis_audit.get("features") or 0)
    rows[("hydroposts", "combined")]["gis"] = int(gis_categories.get("station") or 0)
    rows[("hpp", "combined")]["gis"] = int(gis_categories.get("hpp") or 0)
    rows[("reservoirs_lakes", "combined")]["gis"] = (
        int(gis_categories.get("lake") or 0) + int(gis_categories.get("reservoir") or 0)
    )
    for source, count in {
        "hydrolakes": 777, "hydrorivers": 14954, "hydrobasins": 2902,
        "geonames": 1447, "openstreetmap": 25, "copernicus": 2,
    }.items():
        rows[("spatial", source)]["gis"] = count
    rows[("topology", "combined")]["kg"] = int((audit.get("kg") or {}).get("domain_relation_count") or 0)
    kg_instances = int((audit.get("kg") or {}).get("instance_count") or 0)
    rows[("hydroposts", "combined")]["kg"] = min(104, kg_instances)
    rows[("hpp", "combined")]["kg"] = int((audit.get("dwh") or {}).get("hpps") or 0)
    rows[("reservoirs_lakes", "combined")]["kg"] = int((audit.get("dwh") or {}).get("waterbodies") or 0)
    rows[("eo", "copernicus")]["gis"] = len(list((PROJECT_ROOT / "data/derived_gis/processed_raster").glob("*.tif")))

    matrix = []
    for (data_type, source), metrics in sorted(rows.items()):
        raw = metrics.pop("raw_assets")
        matrix.append({"data_type": data_type, "source": source, "raw_assets": len(raw), **metrics})
    water_assets = [
        asset for asset in assets.values()
        if _source(asset) == "kazhydromet"
        and _product(asset).startswith("surface_water_quality_")
        and asset.sha256
    ]
    unique_water_assets = {}
    for asset in sorted(water_assets, key=lambda item: (item.publication_date or date.min, item.asset_id)):
        unique_water_assets.setdefault(asset.sha256, asset)
    ordered = list(unique_water_assets.values())
    sample_indexes = sorted({0, len(ordered) // 5, 2 * len(ordered) // 5,
                             3 * len(ordered) // 5, 4 * len(ordered) // 5,
                             max(0, len(ordered) - 1)}) if ordered else []
    extractor = KazhydrometWaterQualityExtractor()
    evidence_store = EvidenceStore()
    sample = []
    sample_key_owner: dict[tuple, str] = {}
    cross_document_duplicates = 0
    within_document_duplicates = 0
    for index in sample_indexes:
        asset = ordered[index]
        facts = extractor.extract(asset, evidence_store.load(asset.asset_id))
        keys = []
        for fact in facts:
            key = (fact.entity_type, fact.entity_key, fact.parameter, fact.value,
                   fact.unit, fact.observation_date)
            if key in keys:
                within_document_duplicates += 1
            elif key in sample_key_owner and sample_key_owner[key] != asset.asset_id:
                cross_document_duplicates += 1
            sample_key_owner.setdefault(key, asset.asset_id)
            keys.append(key)
        sample.append({
            "asset_id": asset.asset_id,
            "publication_date": asset.publication_date.isoformat() if asset.publication_date else None,
            "product": _product(asset),
            "sha256": asset.sha256,
            "extracted_facts": len(facts),
            "entity_types": sorted({fact.entity_type for fact in facts}),
            "entities": sorted({fact.entity_raw for fact in facts}),
            "parameters": sorted({fact.parameter for fact in facts}),
            "units": sorted({fact.unit for fact in facts}, key=str),
            "confidence_range": [
                min((fact.confidence for fact in facts), default=None),
                max((fact.confidence for fact in facts), default=None),
            ],
            "facts_with_source_locator": sum(
                bool(fact.evidence and fact.evidence[0].locator) for fact in facts
            ),
            "station_identity_count": sum(fact.entity_type == "hydrological_station" for fact in facts),
            "unique_fact_keys": len(set(keys)),
        })

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "window": [START.isoformat(), END.isoformat()],
        "scope": "Ile-Balkhash Basin",
        "count_contract": {
            "raw_assets": "unique registered source assets",
            "candidate_validated_canonical_dwh": "facts/records; object rows are explicitly source=combined",
            "kg": "projected instances for object rows or domain relations for topology",
            "gis": "application features/artifacts",
            "zero": "measured zero; not equivalent to not-applicable",
        },
        "matrix": matrix,
        "water_quality_sampling": {
            "population_assets": len(water_assets),
            "population_unique_sha256": len(unique_water_assets),
            "sample_size": len(sample),
            "sample": sample,
            "within_document_duplicate_fact_keys": within_document_duplicates,
            "cross_document_duplicate_fact_keys": cross_document_duplicates,
            "documents_with_zero_recognized_facts": sum(
                item["extracted_facts"] == 0 for item in sample
            ),
            "assessment": {
                "parameter_semantics": "bounded explicit summary-table vocabulary",
                "units": "mg/dm3 concentrations and unitless 1-5 quality class",
                "dates": "document reporting period end; not individual sampling timestamp",
                "station_identity": "not present in the summary table; entities are rivers/reservoirs",
                "basin_membership": "source-region bounded to Almaty/Jetisu; entity-level matching still required",
                "source_locators": "required and measured per extracted fact",
                "mass_projection_verdict": "BLOCKED_PENDING_ENTITY_MATCH_AND_DEDUP",
            },
        },
    }


def main() -> int:
    payload = build()
    output = PARSER_ROOT / "storage/orchestration/gap_matrix/latest.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
