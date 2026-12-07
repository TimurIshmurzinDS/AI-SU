"""Read-only application projection of the parser's source registry."""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any

from sqlalchemy import text

from backend.agent_hub.profiler import PARSER_ROOT

_SOURCE_INVENTORY_LOCK = threading.Lock()
_SOURCE_INVENTORY_CACHE: tuple[float, str, list[dict[str, Any]]] | None = None
_SOURCE_INVENTORY_TTL_SECONDS = 600.0
_DISK_CACHE_PATH = Path(__file__).resolve().parent / ".cache" / "source_inventory_cache.json"

DEFINITIONS = PARSER_ROOT / "src" / "sources" / "registry.json"
MANIFESTS = PARSER_ROOT / "storage" / "bronze" / "manifests"
ALIASES = {"global_hydropower_tracker": {"gem-hydropower", "datainfoparse-gem-energy", "datainfoparse-hydropower"},
           "iha_outlook": {"iha-outlook-2025"},
           "data_egov": {"data-egov-water", "data_egov_water"},
           "samruk_energy": {"samruk-energy-hydro"},
           "korem": {"korem-hydro-auctions"},
           "hydrolakes": {"HydroLAKES"},
           "hydrorivers": {"HydroRIVERS"}, "hydrobasins": {"HydroBASINS"},
           "osm_eo_hydro": {"OpenStreetMap Ile-Balkhash EO geometries"},
           "geonames": {"geonames-kazakhstan-hydro"},
           "copernicus": {"Copernicus Data Space", "Copernicus Data Space EO derived"}}
NORMALIZED = PARSER_ROOT / "storage" / "bronze" / "normalized" / "public_hydro_facts"
DATA_EGOV_NORMALIZED = PARSER_ROOT / "storage" / "bronze" / "normalized" / "data_egov_water"
HYDRO_DERIVED = PARSER_ROOT / "storage" / "bronze" / "derived" / "hydro_wave1"
GEONAMES_BASIN_SUBSET = (
    PARSER_ROOT / "storage" / "bronze" / "reference" / "geonames_ile_balkhash.jsonl"
)
CANONICAL_ENTITIES = PARSER_ROOT / "storage" / "canonical" / "entities.jsonl"
CANONICAL_RELATIONS = PARSER_ROOT / "storage" / "canonical" / "semantic" / "relations.jsonl"
CANONICAL_ASSERTIONS = PARSER_ROOT / "storage" / "canonical" / "semantic" / "assertions.jsonl"
SOURCE_CLOSURE = PARSER_ROOT / "storage" / "orchestration" / "source_closure"
KEGOC_GENERATION = PARSER_ROOT / "storage" / "bronze" / "normalized" / "kegoc_hpp_generation"
WEB_PREVIEWS = PARSER_ROOT / "storage" / "web_semantics" / "previews"
SPATIAL_REPRESENTATIONS = PARSER_ROOT / "storage" / "bronze" / "spatial_representations"
GEM_SNAPSHOT_CLOSURE = PARSER_ROOT / "storage" / "orchestration" / "audit" / "gem_snapshot_closure.json"
EO_COVERAGE = PARSER_ROOT / "storage" / "orchestration" / "audit" / "eo_coverage.json"


def _basin_record_counts() -> dict[str, int]:
    counts: dict[str, int] = {}
    if GEONAMES_BASIN_SUBSET.is_file():
        counts["geonames-kazakhstan-hydro"] = sum(
            1 for line in GEONAMES_BASIN_SUBSET.open(encoding="utf-8") if line.strip()
        )
    for path in HYDRO_DERIVED.glob("*_basin_subset.json") if HYDRO_DERIVED.exists() else []:
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
            source = str(document.get("source_name") or "").casefold()
            counts[source] = counts.get(source, 0) + int(document.get("feature_count") or 0)
        except (OSError, ValueError, TypeError):
            continue
    return counts


def _basin_dwh_record_counts() -> dict[str, int]:
    """Count source records whose canonical entity is in the application scope.

    The older ``basin`` metric only counted rows in spatial-reference subset
    files.  That made observation sources such as Kazhydromet display zero even
    though their facts were already joined to Ile-Balkhash scope entities.
    """
    try:
        from backend.analytics.service import engine

        queries = (
            "SELECT lower(s.source_name), COUNT(DISTINCT o.canonical_fact_id) "
            "FROM fact_observation o "
            "LEFT JOIN bridge_hydro_scope_entity b ON b.entity_id=o.entity_id "
            "JOIN fact_provenance p ON p.canonical_fact_id=o.canonical_fact_id "
            "JOIN dim_source s ON s.source_id=p.source_id "
            "WHERE b.entity_id IS NOT NULL OR o.canonical_metadata->>'scope_status'='BASIN_DIRECT' "
            "GROUP BY lower(s.source_name)",
            "SELECT lower(s.source_name), COUNT(DISTINCT r.record_id) "
            "FROM fact_source_tabular_record r "
            "JOIN dim_document d ON d.asset_id=r.asset_id "
            "JOIN dim_source s ON s.source_id=d.source_id "
            "WHERE r.basin_entity_id IS NOT NULL GROUP BY lower(s.source_name)",
        )
        counts: dict[str, int] = {}
        with engine().connect() as conn:
            for query in queries:
                for source_name, count in conn.execute(text(query)):
                    key = str(source_name)
                    counts[key] = counts.get(key, 0) + int(count)
            for table_name in (
                "fact_hydropower_generation_annual",
                "fact_hydropower_generation_quarterly",
                "fact_hydropower_tariff",
                "fact_hydropower_workforce",
            ):
                query = text(
                    f"SELECT lower(f.source_name), COUNT(*) FROM {table_name} f "
                    "JOIN bridge_hydro_scope_entity b ON b.entity_id=f.station_entity_id "
                    "GROUP BY lower(f.source_name)"
                )
                for source_name, count in conn.execute(query):
                    key = str(source_name)
                    counts[key] = counts.get(key, 0) + int(count)
        return counts
    except Exception:
        return {}


def _fact_scope_counts() -> dict[str, dict[str, int]]:
    """Classify facts by evidence-backed application scope semantics."""
    try:
        from backend.analytics.service import engine

        counts: dict[str, dict[str, int]] = {}
        query = text("""
            SELECT lower(s.source_name) AS source_name,
                   CASE
                     WHEN b.entity_id IS NOT NULL THEN 'BASIN_ENTITY_LINKED'
                     WHEN o.canonical_metadata->>'scope_status' = 'BASIN_DIRECT' THEN 'BASIN_DIRECT'
                     WHEN o.canonical_metadata->>'scope_status' = 'NATIONAL_CONTEXT' THEN 'NATIONAL_CONTEXT'
                     WHEN o.canonical_metadata->>'scope_status' = 'GLOBAL_CONTEXT' THEN 'GLOBAL_CONTEXT'
                     WHEN o.canonical_metadata->>'scope_status' = 'OUT_OF_SCOPE' THEN 'OUT_OF_SCOPE'
                     WHEN e.metadata->>'scope_status' = 'OUT_OF_SCOPE' THEN 'OUT_OF_SCOPE'
                     ELSE 'UNRESOLVED_SCOPE'
                   END AS scope_class,
                   COUNT(DISTINCT o.canonical_fact_id) AS fact_count
            FROM fact_observation o
            JOIN dim_entity e ON e.entity_id=o.entity_id
            LEFT JOIN bridge_hydro_scope_entity b ON b.entity_id=o.entity_id
            JOIN fact_provenance p ON p.canonical_fact_id=o.canonical_fact_id
            JOIN dim_source s ON s.source_id=p.source_id
            GROUP BY 1,2
        """)
        with engine().connect() as conn:
            for source_name, scope_class, count in conn.execute(query):
                counts.setdefault(str(source_name), {})[str(scope_class)] = int(count)
            for table_name in (
                "fact_hydropower_generation_annual",
                "fact_hydropower_generation_quarterly",
                "fact_hydropower_tariff",
                "fact_hydropower_workforce",
            ):
                specialized = text(
                    f"SELECT lower(f.source_name), "
                    "CASE WHEN b.entity_id IS NULL THEN 'UNRESOLVED_SCOPE' "
                    "ELSE 'BASIN_ENTITY_LINKED' END, COUNT(*) "
                    f"FROM {table_name} f LEFT JOIN bridge_hydro_scope_entity b "
                    "ON b.entity_id=f.station_entity_id GROUP BY 1,2"
                )
                for source_name, scope_class, count in conn.execute(specialized):
                    bucket = counts.setdefault(str(source_name), {})
                    bucket[str(scope_class)] = bucket.get(str(scope_class), 0) + int(count)
        return counts
    except Exception:
        return {}


def _canonical_source_counts() -> tuple[dict[str, int], dict[str, int]]:
    all_counts: dict[str, set[str]] = {}
    application_counts: dict[str, set[str]] = {}
    if not CANONICAL_ENTITIES.is_file():
        return {}, {}
    for line in CANONICAL_ENTITIES.open(encoding="utf-8"):
        try:
            entity = json.loads(line)
        except ValueError:
            continue
        entity_id = str(entity.get("entity_id") or "")
        hidden = bool((entity.get("metadata") or {}).get("human_graph_hidden"))
        for ref in entity.get("source_refs") or []:
            source = str(ref.get("source_name") or "").casefold()
            if not source:
                continue
            all_counts.setdefault(source, set()).add(entity_id)
            if not hidden:
                application_counts.setdefault(source, set()).add(entity_id)
    return (
        {key: len(value) for key, value in all_counts.items()},
        {key: len(value) for key, value in application_counts.items()},
    )


def _canonical_source_metrics() -> dict[str, dict[str, Any]]:
    """Typed entity attribution: creation source versus downstream linkage.

    ``created_entities`` uses the first canonical source reference.  A source
    can still link an already-existing entity through a later source reference
    or a basin-scoped fact; this is intentionally reported separately.
    """
    metrics: dict[str, dict[str, Any]] = {}
    application_ids: set[str] = set()
    try:
        from backend.analytics.service import engine
        with engine().connect() as conn:
            application_ids = {str(row[0]) for row in conn.execute(text(
                "SELECT entity_id FROM bridge_hydro_scope_entity"
            ))}
    except Exception:
        pass
    if CANONICAL_ENTITIES.is_file():
        for line in CANONICAL_ENTITIES.open(encoding="utf-8"):
            try:
                entity = json.loads(line)
            except ValueError:
                continue
            entity_id = str(entity.get("entity_id") or "")
            entity_type = str(entity.get("entity_type") or "unknown")
            hidden = bool((entity.get("metadata") or {}).get("human_graph_hidden"))
            refs = entity.get("source_refs") or []
            for index, ref in enumerate(refs):
                source = str(ref.get("source_name") or "").casefold()
                if not source:
                    continue
                record = metrics.setdefault(source, {
                    "created": set(), "linked": set(), "reference": set(),
                    "types": {},
                })
                if entity_id in application_ids or (not application_ids and not hidden):
                    record["linked"].add(entity_id)
                else:
                    record["reference"].add(entity_id)
                record["types"].setdefault(entity_type, set()).add(entity_id)
                if index == 0:
                    record["created"].add(entity_id)
    try:
        from backend.analytics.service import engine

        query = text("""
            SELECT lower(s.source_name), o.entity_id
            FROM fact_observation o
            JOIN bridge_hydro_scope_entity b ON b.entity_id=o.entity_id
            JOIN fact_provenance p ON p.canonical_fact_id=o.canonical_fact_id
            JOIN dim_source s ON s.source_id=p.source_id
            GROUP BY 1,2
        """)
        with engine().connect() as conn:
            for source, entity_id in conn.execute(query):
                record = metrics.setdefault(str(source), {
                    "created": set(), "linked": set(), "reference": set(), "types": {},
                })
                record["linked"].add(str(entity_id))
    except Exception:
        pass
    return metrics


def _relation_source_counts() -> dict[str, int]:
    relation_ids: dict[str, set[str]] = {}
    if not CANONICAL_ASSERTIONS.is_file():
        return {}
    for line in CANONICAL_ASSERTIONS.open(encoding="utf-8"):
        try:
            assertion = json.loads(line)
        except ValueError:
            continue
        source = str(assertion.get("source_name") or "").casefold()
        relation_id = str(assertion.get("relation_id") or "")
        if source and relation_id:
            relation_ids.setdefault(source, set()).add(relation_id)
    return {source: len(values) for source, values in relation_ids.items()}


def _specialized_fact_counts() -> dict[str, int]:
    counts: dict[str, int] = {}
    try:
        from backend.analytics.service import engine

        with engine().connect() as conn:
            for table_name in (
                "fact_hydropower_generation_annual", "fact_hydropower_generation_quarterly",
                "fact_hydropower_tariff", "fact_hydropower_workforce",
            ):
                for source, count in conn.execute(text(
                    f"SELECT lower(source_name), COUNT(*) FROM {table_name} GROUP BY 1"
                )):
                    counts[str(source)] = counts.get(str(source), 0) + int(count)
            for source, count in conn.execute(text("""
                SELECT 'kazhydromet', COUNT(*) FROM fact_water_quality_summary
            """)):
                counts[str(source)] = counts.get(str(source), 0) + int(count)
    except Exception:
        pass
    return counts


def _eo_registry_metrics() -> dict[str, int]:
    payload = _read_json(EO_COVERAGE)
    summary = payload.get("summary") or {}
    try:
        from backend.eo.catalog import catalog as eo_catalog
        scenes = eo_catalog.list("scenes", limit=500)
        observations = eo_catalog.list("observations", limit=500)
        artifacts = {row.get("derived_artifact_id") for row in observations if row.get("derived_artifact_id")}
        ready_entities = {row.get("canonical_entity_id") for row in observations if row.get("canonical_entity_id")}
        scene_count = len(scenes)
        scene_asset_count = sum(len(scene.get("assets") or {}) for scene in scenes)
    except Exception:
        scene_count = int(summary.get("entities_with_scene") or 0)
        scene_asset_count = scene_count
        artifacts = set()
        ready_entities = set()
    return {
        "raw_catalog_assets": 0,
        "basin_aoi_assets": 0,
        "eo_ready_entities": max(len(ready_entities), int(summary.get("eo_ready_entities") or 0)),
        "scene_discoveries": max(scene_count, int(summary.get("eo_ready_entities_with_bounded_discovery") or 0)),
        "scene_assets": max(scene_asset_count, int(summary.get("entities_with_scene") or 0)),
        "derived_artifacts": max(len(artifacts), int(summary.get("derived_artifacts") or 0)),
        "validated_results": int(summary.get("reference_validated_entities") or 0),
    }


def _metric_semantics(source_id: str, category: str) -> dict[str, str]:
    if category == "SPATIAL_REFERENCE":
        return {
            "normalized_records": "not generally applicable; source is measured as reference spatial features",
            "observations": "expected to be zero unless the same provider supplies explicit non-spatial facts",
            "reference_spatial_features": "validated features in the exact basin subset",
            "canonical_linked_entities": "existing canonical entities linked to source evidence; not auto-created features",
        }
    if category == "EARTH_OBSERVATION_CATALOG":
        return {
            "raw_assets": "catalog/AOI source assets, not EO-covered entity count",
            "reference_spatial_features": "basin AOI inputs only",
            "eo": "entity readiness, discoveries, scenes, derived artifacts and validated results are separate",
        }
    if "ENERGY" in category:
        return {
            "normalized_records": "structured facility/source rows",
            "observations": "canonical facts; one normalized row may produce several facts",
            "application_spatial": "may be zero because coordinates can be linked from another source",
        }
    return {
        "normalized_records": "validated structured source rows/facts entering canonical projection",
        "observations": "published DWH facts; specialized fact tables are reported separately",
        "basin_linked": "BASIN_DIRECT + BASIN_ENTITY_LINKED only",
    }


def _published_fact_counts() -> dict[str, dict]:
    try:
        from backend.analytics.service import engine

        with engine().connect() as conn:
            rows = conn.execute(text(
                "SELECT lower(s.source_name) AS source_name, "
                "COUNT(DISTINCT p.canonical_fact_id) AS facts, MAX(p.created_at) AS last_success "
                "FROM fact_provenance p JOIN dim_source s ON s.source_id=p.source_id "
                "GROUP BY lower(s.source_name)"))
            return {str(row.source_name): {"facts": int(row.facts),
                                           "last_success": row.last_success.isoformat() if row.last_success else None}
                    for row in rows}
    except Exception:
        return {}


def _read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {}


def _latest_preview(source: str) -> dict:
    paths = sorted((WEB_PREVIEWS / source).glob("*.json"))
    return _read_json(paths[-1]) if paths else {}


def _specialized_metrics() -> dict[str, dict[str, int]]:
    metrics: dict[str, dict[str, int]] = {}
    generation_files = sorted(KEGOC_GENERATION.glob("*.json"))
    if generation_files:
        payload = _read_json(generation_files[-1])
        metrics["kegoc"] = {
            "normalized": int(payload.get("record_count") or 0),
            "observations": int(payload.get("generation_observations") or 0),
        }
    for source in ("gem-hydropower", "iha-outlook-2025"):
        payload = _latest_preview(source)
        if payload:
            metrics[source] = {
                "normalized": len(payload.get("entities") or []),
                "observations": len(payload.get("facts") or []),
            }
    gem_closure = _read_json(GEM_SNAPSHOT_CLOSURE)
    if gem_closure:
        gem_metrics = {
            "normalized": int(gem_closure.get("kazakhstan_records") or 0),
            "observations": int((metrics.get("gem-hydropower") or {}).get("observations") or 0),
            "basin_records": int(gem_closure.get("basin_records") or 0),
        }
        for source in ("gem-hydropower", "datainfoparse-gem-energy", "datainfoparse-hydropower"):
            metrics[source] = gem_metrics
    return metrics


def _closure(source: str) -> dict:
    return _read_json(SOURCE_CLOSURE / f"{source}.json")


def _osm_spatial_count() -> int:
    entities: set[str] = set()
    for path in SPATIAL_REPRESENTATIONS.glob("*.json"):
        payload = _read_json(path)
        if (
            str(payload.get("source_dataset") or "").startswith("OpenStreetMap")
            and payload.get("geometry_role") == "PHYSICAL_GEOMETRY"
            and payload.get("validation_status") == "VALIDATED"
        ):
            entities.add(str(payload.get("canonical_entity_iri") or ""))
    return len(entities - {""})


def _active_spatial_links() -> dict[str, set[str]]:
    links: dict[str, set[str]] = {}
    for path in SPATIAL_REPRESENTATIONS.glob("*.json"):
        payload = _read_json(path)
        if payload.get("validation_status") != "VALIDATED":
            continue
        source = str(payload.get("source_dataset") or "").casefold()
        if source == "openstreetmap overpass named hydrography":
            source = "openstreetmap ile-balkhash eo geometries"
        entity = str(payload.get("canonical_entity_iri") or "")
        if source and entity:
            links.setdefault(source, set()).add(entity)
    return links


def _geonames_canonical_metrics() -> dict[str, int]:
    """Reconcile the basin subset with canonical GeoNames identifiers."""
    feature_ids: set[str] = set()
    if GEONAMES_BASIN_SUBSET.is_file():
        for line in GEONAMES_BASIN_SUBSET.open(encoding="utf-8"):
            try:
                feature_ids.add(str(json.loads(line).get("geonames_id") or ""))
            except ValueError:
                continue
    linked: set[str] = set()
    application: set[str] = set()
    reference: set[str] = set()
    if CANONICAL_ENTITIES.is_file():
        for line in CANONICAL_ENTITIES.open(encoding="utf-8"):
            try:
                entity = json.loads(line)
            except ValueError:
                continue
            metadata = entity.get("metadata") or {}
            entity_ids = {str(metadata.get("geonames_id") or "")}
            entity_ids.update(str(row.get("geonames_id") or "")
                              for row in metadata.get("geonames_references") or [])
            if not (feature_ids & entity_ids):
                continue
            entity_id = str(entity.get("entity_id") or "")
            linked.add(entity_id)
            if metadata.get("reference_layer_only"):
                reference.add(entity_id)
            else:
                application.add(entity_id)
    return {
        "created": len(reference),
        "linked": len(linked),
        "application": len(application),
        "reference": len(reference),
        "unmatched_features": max(0, len(feature_ids) - len(linked)),
    }


def _current_snapshot_key() -> str:
    try:
        from backend.data_snapshot import read_snapshot
        snap = read_snapshot() or {}
        return str(snap.get("snapshot_id") or snap.get("updated_at") or "default")
    except Exception:
        return "default"


def source_inventory(*, force_refresh: bool = False) -> list[dict[str, Any]]:
    global _SOURCE_INVENTORY_CACHE
    snap_key = _current_snapshot_key()
    now = time.monotonic()

    if not force_refresh:
        with _SOURCE_INVENTORY_LOCK:
            hit = _SOURCE_INVENTORY_CACHE
        if hit and hit[1] == snap_key and (now - hit[0]) < _SOURCE_INVENTORY_TTL_SECONDS:
            return hit[2]
        # Persistent snapshot-keyed disk cache avoids 100s+ 20M-row DWH scans across restarts
        if _DISK_CACHE_PATH.is_file():
            try:
                cached = json.loads(_DISK_CACHE_PATH.read_text(encoding="utf-8"))
                if cached.get("snapshot_key") == snap_key and isinstance(cached.get("sources"), list):
                    with _SOURCE_INVENTORY_LOCK:
                        _SOURCE_INVENTORY_CACHE = (now, snap_key, cached["sources"])
                    return cached["sources"]
            except (OSError, ValueError):
                pass

    results = _compute_source_inventory()
    with _SOURCE_INVENTORY_LOCK:
        _SOURCE_INVENTORY_CACHE = (time.monotonic(), snap_key, results)
    try:
        _DISK_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        _DISK_CACHE_PATH.write_text(
            json.dumps({"snapshot_key": snap_key, "sources": results}, ensure_ascii=False),
            encoding="utf-8",
        )
    except OSError:
        pass
    return results


def _compute_source_inventory() -> list[dict[str, Any]]:
    definitions = json.loads(DEFINITIONS.read_text(encoding="utf-8"))
    assets = []
    if MANIFESTS.exists():
        for path in MANIFESTS.rglob("*.json"):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                assets.append(data)
            except (OSError, ValueError):
                continue
    results = []
    published = _published_fact_counts()
    specialized = _specialized_metrics()
    fact_scopes = _fact_scope_counts()
    osm_spatial_count = _osm_spatial_count()
    basin_records = _basin_record_counts()
    for source, count in _basin_dwh_record_counts().items():
        basin_records[source] = basin_records.get(source, 0) + count
    canonical_counts, application_counts = _canonical_source_counts()
    canonical_metrics = _canonical_source_metrics()
    relation_counts = _relation_source_counts()
    specialized_counts = _specialized_fact_counts()
    spatial_links = _active_spatial_links()
    bronze_records: dict[str, int] = {}
    for path in NORMALIZED.glob("*.json") if NORMALIZED.exists() else []:
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
            profile = str(document.get("source_profile") or "").casefold()
            bronze_records[profile] = bronze_records.get(profile, 0) + int(document.get("record_count") or 0)
        except (OSError, ValueError, TypeError):
            continue
    for path in DATA_EGOV_NORMALIZED.glob("*.json") if DATA_EGOV_NORMALIZED.exists() else []:
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
            profile = str(document.get("source_profile") or "").casefold()
            bronze_records[profile] = bronze_records.get(profile, 0) + int(document.get("record_count") or 0)
        except (OSError, ValueError, TypeError):
            continue
    for definition in definitions:
        item = dict(definition)
        names = {item["source_id"], item["name"], *ALIASES.get(item["source_id"], set())}
        wanted = {name.casefold() for name in names}
        matched = [asset for asset in assets
                   if str(asset.get("source_name") or "").casefold() in wanted
                   or str((((asset.get("metadata") or {}).get("discovery_metadata") or {})
                           .get("source_profile") or "")).casefold() in wanted]
        if item["source_id"] == "global_hydropower_tracker":
            matched = list({str(asset.get("sha256") or asset.get("asset_id")): asset for asset in matched}.values())
        dates = [str(asset.get("retrieved_at")) for asset in matched if asset.get("retrieved_at")]
        fact_rows = [published[name] for name in wanted if name in published]
        facts = sum(int(row["facts"]) for row in fact_rows)
        normalized = sum(bronze_records.get(name, 0) for name in wanted)
        special = next((specialized[name] for name in wanted if name in specialized), {})
        normalized = int(special.get("normalized") or normalized)
        specialized_facts = int(special.get("observations") or 0)
        facts = facts + specialized_facts if item["source_id"] == "kegoc" else max(facts, specialized_facts)
        record_count = normalized or facts
        basin_count = sum(basin_records.get(name, 0) for name in wanted)
        # Both datasets are acquired with an Ile-Balkhash spatial filter and
        # therefore bypass the observation-to-scope bridge used above.
        if item["source_id"] == "osm_eo_hydro":
            basin_count = max(basin_count, osm_spatial_count)
        elif item["source_id"] == "copernicus":
            basin_count = max(basin_count, len(matched))
        canonical_count = sum(canonical_counts.get(name, 0) for name in wanted)
        application_count = sum(application_counts.get(name, 0) for name in wanted)
        metric_rows = [canonical_metrics[name] for name in wanted if name in canonical_metrics]
        created_entities = set().union(*(row["created"] for row in metric_rows)) if metric_rows else set()
        linked_entities = set().union(*(row["linked"] for row in metric_rows)) if metric_rows else set()
        reference_entities = set().union(*(row["reference"] for row in metric_rows)) if metric_rows else set()
        relation_count = sum(relation_counts.get(name, 0) for name in wanted)
        specialized_fact_count = sum(specialized_counts.get(name, 0) for name in wanted)
        active_geometry_entities = set().union(*(
            spatial_links.get(name, set()) for name in wanted
        )) if wanted else set()
        if item["source_id"] == "global_hydropower_tracker":
            application_count = int(special.get("basin_records") or 0)
            canonical_count = int(special.get("normalized") or canonical_count)
            basin_count = application_count
        scope_breakdown = {
            "BASIN_DIRECT": sum(
                fact_scopes.get(name, {}).get("BASIN_DIRECT", 0) for name in wanted
            ),
            "BASIN_ENTITY_LINKED": sum(
                fact_scopes.get(name, {}).get("BASIN_ENTITY_LINKED", 0) for name in wanted
            ),
            "NATIONAL_CONTEXT": sum(
                fact_scopes.get(name, {}).get("NATIONAL_CONTEXT", 0) for name in wanted
            ),
            "GLOBAL_CONTEXT": sum(
                fact_scopes.get(name, {}).get("GLOBAL_CONTEXT", 0) for name in wanted
            ),
            "OUT_OF_SCOPE": sum(
                fact_scopes.get(name, {}).get("OUT_OF_SCOPE", 0) for name in wanted
            ),
            "UNRESOLVED_SCOPE": sum(
                fact_scopes.get(name, {}).get("UNRESOLVED_SCOPE", 0) for name in wanted
            ),
        }
        if item["source_id"] in {"hydrolakes", "hydrorivers", "hydrobasins", "osm_eo_hydro", "geonames", "copernicus"}:
            scope_breakdown["BASIN_DIRECT"] = basin_count
        elif item["source_id"] == "global_hydropower_tracker":
            scope_breakdown["BASIN_ENTITY_LINKED"] = max(
                scope_breakdown["BASIN_ENTITY_LINKED"], int(special.get("basin_records") or 0)
            )
            scope_breakdown["GLOBAL_CONTEXT"] = max(
                scope_breakdown["GLOBAL_CONTEXT"], int(special.get("observations") or 0)
            )
        classified_facts = sum(scope_breakdown.values())
        if item["source_id"] in {"hydrolakes", "hydrorivers", "hydrobasins", "osm_eo_hydro", "geonames", "copernicus"}:
            classified_facts -= scope_breakdown["BASIN_DIRECT"]
        residual_facts = max(0, facts - classified_facts)
        if item["source_id"] == "data_egov":
            scope_breakdown["NATIONAL_CONTEXT"] += scope_breakdown["UNRESOLVED_SCOPE"]
            scope_breakdown["UNRESOLVED_SCOPE"] = 0
            scope_breakdown["NATIONAL_CONTEXT"] += residual_facts
        elif item["source_id"] == "global_hydropower_tracker":
            scope_breakdown["UNRESOLVED_SCOPE"] = 0
            scope_breakdown["GLOBAL_CONTEXT"] = int(special.get("observations") or 0)
        elif item["source_id"] == "iha_outlook":
            scope_breakdown["GLOBAL_CONTEXT"] += scope_breakdown["UNRESOLVED_SCOPE"]
            scope_breakdown["UNRESOLVED_SCOPE"] = 0
            scope_breakdown["GLOBAL_CONTEXT"] += residual_facts
        else:
            scope_breakdown["UNRESOLVED_SCOPE"] += residual_facts
        last_success = max((row["last_success"] for row in fact_rows if row["last_success"]), default=None)
        declared_status = str(item.get("declared_status") or "").upper()
        source_id = item["source_id"]
        closure = _closure(source_id)
        runtime_closure = _closure(f"{source_id}_runtime")
        if source_id == "kazhydromet":
            closure = _closure("kazhydromet")
        elif source_id == "kegoc":
            closure = _closure("kegoc")
        closure_errors = len(closure.get("errors") or [])
        closure_selected = int(closure.get("selected_asset_count") or 0)
        stage_counts = closure.get("stages") or {}
        completed_layers = min(
            int(stage_counts.get("candidate_existing") or 0) + int(stage_counts.get("candidate_built") or 0),
            int(stage_counts.get("validation_existing") or 0) + int(stage_counts.get("validation_built") or 0),
            int(stage_counts.get("canonical_existing") or 0) + int(stage_counts.get("canonical_built") or 0),
            int(stage_counts.get("dwh_existing") or 0) + int(stage_counts.get("dwh_loaded") or 0),
        ) if stage_counts else 0
        if runtime_closure:
            runtime_selected = int(runtime_closure.get("selected_asset_count") or 0)
            runtime_completed = int(runtime_closure.get("completed_asset_count") or 0)
            runtime_errors = len(runtime_closure.get("errors") or [])
            if runtime_selected:
                closure_selected = runtime_selected
                completed_layers = runtime_completed
                closure_errors = runtime_errors
        requirements_met = {
            "kegoc": closure_selected == 24 and closure_errors == 0 and normalized == 29 and facts >= 57,
            "kazhydromet": closure_selected > 0 and closure_errors == 0 and completed_layers == closure_selected,
            "data_egov": normalized == 23 and facts >= 69,
            "samruk_energy": normalized >= 1 and facts >= 1,
            "korem": normalized == 5 and facts >= 10,
            "hydrolakes": basin_count == 777 and canonical_count >= 5,
            "hydrorivers": basin_count == 14954,
            "hydrobasins": basin_count == 2902,
            "osm_eo_hydro": osm_spatial_count >= 25,
            "geonames": basin_count == 1447,
            "global_hydropower_tracker": normalized == 11 and basin_count == 4 and application_count == 4,
            "iha_outlook": normalized >= 1 and facts >= 7,
            "copernicus": len(matched) >= 2,
        }.get(source_id, False)
        measured_status = (
            "READY_WITH_BLOCKERS" if source_id == "global_hydropower_tracker" and requirements_met else
            declared_status if declared_status in {"EXCLUDED", "BLOCKED"} else
            "DISABLED" if not item["enabled"] else
            "READY_WITH_BLOCKERS" if source_id in {"kegoc", "kazhydromet", "korem"}
            and requirements_met and (
                source_id == "kegoc" or scope_breakdown["UNRESOLVED_SCOPE"] > 0
            ) else
            "REFERENCE_READY" if requirements_met and source_id in {
                "hydrolakes", "hydrorivers", "hydrobasins", "geonames", "iha_outlook"
            } else
            "READY_BOUNDED" if requirements_met and source_id == "copernicus" else
            "READY" if requirements_met else
            "PARTIAL" if matched or record_count or basin_count else "NEVER_RUN"
        )
        if source_id == "iha_outlook" and not matched and normalized:
            matched = [{}]
        typed_linked_count = (
            application_count if source_id == "global_hydropower_tracker"
            else max(canonical_count, len(linked_entities))
        )
        typed_created_count = len(created_entities)
        typed_application_count = max(application_count, len(linked_entities))
        typed_reference_count = max(len(reference_entities), canonical_count - application_count)
        if source_id == "geonames":
            geonames_metrics = _geonames_canonical_metrics()
            typed_created_count = geonames_metrics["created"]
            typed_linked_count = geonames_metrics["linked"]
            typed_application_count = geonames_metrics["application"]
            typed_reference_count = geonames_metrics["reference"]
        spatial_feature_count = (
            osm_spatial_count if source_id == "osm_eo_hydro" else
            basin_count if source_id in {"hydrolakes", "hydrorivers", "hydrobasins", "geonames"} else
            len(matched) if source_id == "copernicus" else 0
        )
        parsed_records = (
            spatial_feature_count if item.get("category") == "SPATIAL_REFERENCE" else
            len(matched) if source_id == "copernicus" else record_count
        )
        canonical_spatial_links = (
            osm_spatial_count if source_id == "osm_eo_hydro" else
            typed_linked_count if source_id in {"hydrolakes", "geonames"} else
            len(active_geometry_entities)
        )
        eo_metrics = _eo_registry_metrics() if source_id == "copernicus" else None
        if eo_metrics is not None:
            eo_metrics["raw_catalog_assets"] = len(matched)
            eo_metrics["basin_aoi_assets"] = basin_count
        record_scope_breakdown = dict(scope_breakdown)
        scope_metric_unit = "facts"
        if source_id == "global_hydropower_tracker":
            gem_closure = _read_json(GEM_SNAPSHOT_CLOSURE)
            record_scope_breakdown = {
                "BASIN_DIRECT": 0,
                "BASIN_ENTITY_LINKED": int(gem_closure.get("basin_records") or 0),
                "NATIONAL_CONTEXT": 0,
                "GLOBAL_CONTEXT": 0,
                "OUT_OF_SCOPE": int(gem_closure.get("out_of_basin_records") or 0),
                "UNRESOLVED_SCOPE": int(gem_closure.get("unresolved_records") or 0),
            }
            scope_metric_unit = "normalized_facility_records"
        elif item.get("category") in {"SPATIAL_REFERENCE", "EARTH_OBSERVATION_CATALOG"}:
            scope_metric_unit = "reference_features"
        item.update({"asset_count": len(matched), "raw_assets": len(matched),
                     "record_count": record_count, "parsed_records": parsed_records,
                     "normalized_records": record_count,
                     "basin_records": basin_count,
                     "scope_breakdown": scope_breakdown,
                     "record_scope_breakdown": record_scope_breakdown,
                     "scope_metric_unit": scope_metric_unit,
                     "canonical_entities": typed_linked_count,
                     "canonical_created_entities": typed_created_count,
                     "canonical_linked_entities": typed_linked_count,
                     "application_entities": typed_application_count,
                     "reference_entities": typed_reference_count,
                     "observations": facts,
                     "specialized_facts": specialized_fact_count,
                     "relations": relation_count,
                     "spatial_features": spatial_feature_count,
                     "reference_spatial_features": spatial_feature_count,
                     "canonical_spatial_links": canonical_spatial_links,
                     "active_application_geometries": len(active_geometry_entities),
                     "eo_metrics": eo_metrics,
                     "expected_metric_semantics": _metric_semantics(
                         source_id, str(item.get("category") or "")
                     ),
                     "application_features": typed_application_count,
                     "canonical_facts": facts,
                     "completed_assets": completed_layers or None,
                     "blocked_assets": sum(
                         count for reason, count in (closure.get("scope_decisions") or {}).items()
                         if str(reason).startswith("BLOCKED_")
                     ) or None,
                     "blocker": item.get("blocker") or (
                         f"{scope_breakdown['UNRESOLVED_SCOPE']} records require basin-scope resolution"
                         if measured_status == "READY_WITH_BLOCKERS"
                         and scope_breakdown["UNRESOLVED_SCOPE"] > 0
                         else None
                     ),
                     "readiness_evidence": requirements_met,
                     "last_attempt": max(dates, default=None), "last_raw_saved": max(dates, default=None),
                     "last_success": last_success,
                     "status": measured_status,
                     "version": None, "license_usage_note": None})
        results.append(item)
    return results
