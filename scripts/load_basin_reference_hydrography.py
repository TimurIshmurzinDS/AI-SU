"""Load the exact-basin HydroSHEDS reference inventory into DWH and GraphDB.

Reference reaches, polygons and sub-basins are deliberately not promoted to
named canonical application entities.  Explicit bridges are created only for
stable source IDs or unique exact names already backed by the canonical store.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from shapely.geometry import shape
from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[1]
PARSER = ROOT / "AI-For-Energy-parser"
SUBSETS = PARSER / "storage" / "bronze" / "derived" / "hydro_wave1"
REPORT = PARSER / "storage" / "orchestration" / "audit" / "basin_reference_hydrography.json"
sys.path.insert(0, str(ROOT))

from backend.analytics.service import engine

BASIN_IRI = "https://aiforenergy.kz/id/basin/ile-balkhash"
BASIN_NAME = "Ile-Balkhash Basin"

SCHEMA = """
CREATE TABLE IF NOT EXISTS dim_basin_reference_feature (
    reference_feature_id TEXT PRIMARY KEY,
    source_name TEXT NOT NULL,
    source_feature_id TEXT NOT NULL,
    feature_type TEXT NOT NULL,
    feature_name TEXT,
    geometry_type TEXT NOT NULL,
    geometry JSONB NOT NULL,
    centroid_latitude DOUBLE PRECISION,
    centroid_longitude DOUBLE PRECISION,
    bounds JSONB NOT NULL,
    properties JSONB NOT NULL,
    source_asset_id TEXT NOT NULL,
    source_checksum TEXT NOT NULL,
    content_checksum TEXT NOT NULL,
    scope_name TEXT NOT NULL DEFAULT 'Ile-Balkhash Basin',
    scope_method TEXT NOT NULL DEFAULT 'source geometry intersects validated basin polygon',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(source_name, source_feature_id)
);
CREATE INDEX IF NOT EXISTS idx_basin_reference_feature_type
  ON dim_basin_reference_feature(feature_type, source_name);
CREATE INDEX IF NOT EXISTS idx_basin_reference_feature_centroid
  ON dim_basin_reference_feature(centroid_latitude, centroid_longitude);

CREATE TABLE IF NOT EXISTS bridge_basin_reference_topology (
    upstream_reference_feature_id TEXT NOT NULL
      REFERENCES dim_basin_reference_feature(reference_feature_id) ON DELETE CASCADE,
    predicate TEXT NOT NULL,
    downstream_reference_feature_id TEXT NOT NULL
      REFERENCES dim_basin_reference_feature(reference_feature_id) ON DELETE CASCADE,
    evidence JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY(upstream_reference_feature_id, predicate, downstream_reference_feature_id)
);

CREATE TABLE IF NOT EXISTS bridge_canonical_hydro_reference (
    entity_id TEXT NOT NULL REFERENCES dim_entity(entity_id) ON DELETE CASCADE,
    reference_feature_id TEXT NOT NULL
      REFERENCES dim_basin_reference_feature(reference_feature_id) ON DELETE CASCADE,
    relation_type TEXT NOT NULL,
    match_method TEXT NOT NULL,
    confidence DOUBLE PRECISION NOT NULL,
    evidence JSONB NOT NULL,
    validation_status TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY(entity_id, reference_feature_id, relation_type)
);

CREATE OR REPLACE VIEW vw_basin_reference_hydrography AS
SELECT reference_feature_id, source_name, source_feature_id, feature_type,
       feature_name, geometry_type, geometry, centroid_latitude,
       centroid_longitude, bounds, properties, source_asset_id,
       source_checksum, content_checksum, scope_name, scope_method
FROM dim_basin_reference_feature;

CREATE OR REPLACE VIEW vw_basin_hydro_inventory AS
SELECT 'CANONICAL'::TEXT AS inventory_layer, e.entity_id AS feature_id,
       e.entity_type AS feature_type, e.canonical_name AS feature_name,
       NULL::TEXT AS source_name, NULL::TEXT AS source_feature_id,
       s.scope_name, e.metadata
FROM dim_entity e JOIN bridge_hydro_scope_entity s ON s.entity_id=e.entity_id
WHERE e.entity_type IN ('river','lake','reservoir','hydrological_station','hydropower_plant')
UNION ALL
SELECT 'REFERENCE'::TEXT, r.reference_feature_id, r.feature_type,
       r.feature_name, r.source_name, r.source_feature_id, r.scope_name,
       jsonb_build_object('geometry_type',r.geometry_type,
                          'source_asset_id',r.source_asset_id,
                          'source_checksum',r.source_checksum)
FROM dim_basin_reference_feature r;
"""


def _clean_name(value: Any) -> str | None:
    name = str(value or "").strip()
    return None if not name or name == "-999" else name


def _name_key(value: Any) -> str:
    return re.sub(r"[^0-9a-zа-яәғқңөұүһі]+", "", str(value or "").casefold().replace("ё", "е"))


def _reference_id(source_name: str, source_feature_id: Any) -> str:
    slug = source_name.lower().replace("hydro", "hydro-")
    return f"ref-{slug}-{source_feature_id}"


def _feature_record(manifest: dict[str, Any], feature: dict[str, Any]) -> dict[str, Any]:
    source = manifest["source_name"]
    properties = feature.get("properties") or {}
    id_field = manifest["feature_id_field"]
    source_id = properties.get(id_field)
    if source_id is None:
        raise ValueError(f"{source}: missing {id_field}")
    geometry = feature.get("geometry")
    parsed = shape(geometry)
    if parsed.is_empty or not parsed.is_valid:
        raise ValueError(f"{source}:{source_id}: invalid geometry")
    if source == "HydroRIVERS":
        feature_type, name = "river_reach", None
    elif source == "HydroLAKES":
        lake_type = int(properties.get("Lake_type") or 1)
        feature_type = "reservoir_polygon" if lake_type == 2 else "lake_polygon"
        name = _clean_name(properties.get("Lake_name"))
    else:
        level = int(manifest.get("hydrobasins_level") or 0)
        feature_type, name = f"subbasin_l{level}", None
    centroid = parsed.representative_point()
    canonical = json.dumps({"geometry": geometry, "properties": properties}, sort_keys=True,
                           separators=(",", ":"), default=str).encode("utf-8")
    return {
        "reference_feature_id": _reference_id(source, source_id),
        "source_name": source,
        "source_feature_id": str(source_id),
        "feature_type": feature_type,
        "feature_name": name,
        "geometry_type": parsed.geom_type,
        "geometry": json.dumps(geometry, ensure_ascii=False, separators=(",", ":")),
        "centroid_latitude": float(centroid.y),
        "centroid_longitude": float(centroid.x),
        "bounds": json.dumps(list(parsed.bounds)),
        "properties": json.dumps(properties, ensure_ascii=False, default=str),
        "source_asset_id": manifest["source_asset_id"],
        "source_checksum": manifest["source_sha256"],
        "content_checksum": hashlib.sha256(canonical).hexdigest(),
    }


def _subsets() -> list[tuple[dict[str, Any], dict[str, Any]]]:
    result = []
    for manifest_path in sorted(SUBSETS.glob("*_basin_subset.json")):
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        collection = json.loads(manifest_path.with_suffix(".geojson").read_text(encoding="utf-8"))
        if len(collection.get("features") or []) != int(manifest["feature_count"]):
            raise ValueError(f"FEATURE_COUNT_MISMATCH:{manifest['source_name']}")
        result.append((manifest, collection))
    return result


def _canonical_name_index(connection) -> tuple[dict[tuple[str, str], set[str]], dict[str, str]]:
    rows = connection.execute(text("""
      SELECT e.entity_id,e.entity_type,e.canonical_name,e.metadata,
             ARRAY_REMOVE(ARRAY_AGG(a.alias),NULL) aliases
      FROM dim_entity e JOIN bridge_hydro_scope_entity s ON s.entity_id=e.entity_id
      LEFT JOIN bridge_entity_alias a ON a.entity_id=e.entity_id
      WHERE e.entity_type IN ('lake','reservoir')
      GROUP BY e.entity_id,e.entity_type,e.canonical_name,e.metadata
    """)).mappings()
    names: dict[tuple[str, str], set[str]] = {}
    hydro_ids: dict[str, str] = {}
    for row in rows:
        for name in [row["canonical_name"], *(row["aliases"] or [])]:
            names.setdefault((str(row["entity_type"]), _name_key(name)), set()).add(str(row["entity_id"]))
        hydrolakes_id = (row["metadata"] or {}).get("hydrolakes_id")
        if hydrolakes_id is not None:
            hydro_ids[str(hydrolakes_id)] = str(row["entity_id"])
    return names, hydro_ids


def load(*, apply: bool, publish_graph: bool) -> dict[str, Any]:
    sources = _subsets()
    records = [_feature_record(manifest, feature)
               for manifest, collection in sources for feature in collection.get("features") or []]
    counts: dict[str, int] = {}
    for row in records:
        counts[row["feature_type"]] = counts.get(row["feature_type"], 0) + 1
    if not apply:
        return {"state": "DRY_RUN", "features": len(records), "feature_types": counts}

    database = engine()
    with database.begin() as connection:
        for statement in [item.strip() for item in SCHEMA.split(";\n") if item.strip()]:
            connection.execute(text(statement))
        existing = {
            str(row.reference_feature_id): str(row.content_checksum)
            for row in connection.execute(text(
                "SELECT reference_feature_id,content_checksum FROM dim_basin_reference_feature"
            ))
        }
        statement = text("""
          INSERT INTO dim_basin_reference_feature(
            reference_feature_id,source_name,source_feature_id,feature_type,feature_name,
            geometry_type,geometry,centroid_latitude,centroid_longitude,bounds,properties,
            source_asset_id,source_checksum,content_checksum
          ) VALUES (
            :reference_feature_id,:source_name,:source_feature_id,:feature_type,:feature_name,
            :geometry_type,CAST(:geometry AS JSONB),:centroid_latitude,:centroid_longitude,
            CAST(:bounds AS JSONB),CAST(:properties AS JSONB),:source_asset_id,
            :source_checksum,:content_checksum
          ) ON CONFLICT(reference_feature_id) DO UPDATE SET
            feature_type=EXCLUDED.feature_type,feature_name=EXCLUDED.feature_name,
            geometry_type=EXCLUDED.geometry_type,geometry=EXCLUDED.geometry,
            centroid_latitude=EXCLUDED.centroid_latitude,
            centroid_longitude=EXCLUDED.centroid_longitude,bounds=EXCLUDED.bounds,
            properties=EXCLUDED.properties,source_asset_id=EXCLUDED.source_asset_id,
            source_checksum=EXCLUDED.source_checksum,content_checksum=EXCLUDED.content_checksum,
            updated_at=NOW()
          WHERE dim_basin_reference_feature.content_checksum IS DISTINCT FROM EXCLUDED.content_checksum
        """)
        connection.execute(statement, records)
        desired_ids = {row["reference_feature_id"] for row in records}
        stale = sorted(set(existing) - desired_ids)
        if stale:
            connection.execute(text(
                "DELETE FROM dim_basin_reference_feature WHERE reference_feature_id = ANY(:ids)"
            ), {"ids": stale})

        river_ids = {row["source_feature_id"]: row["reference_feature_id"]
                     for row in records if row["source_name"] == "HydroRIVERS"}
        topology = []
        for row in records:
            if row["source_name"] != "HydroRIVERS":
                continue
            props = json.loads(row["properties"])
            downstream = str(props.get("NEXT_DOWN") or "0")
            if downstream in river_ids and downstream != row["source_feature_id"]:
                topology.append({
                    "upstream": row["reference_feature_id"], "downstream": river_ids[downstream],
                    "evidence": json.dumps({"source_name": "HydroRIVERS",
                        "source_asset_id": row["source_asset_id"],
                        "source_field": "NEXT_DOWN", "source_value": downstream}),
                })
        connection.execute(text("DELETE FROM bridge_basin_reference_topology"))
        if topology:
            connection.execute(text("""
              INSERT INTO bridge_basin_reference_topology(
                upstream_reference_feature_id,predicate,downstream_reference_feature_id,evidence
              ) VALUES (:upstream,'FLOWS_INTO_REACH',:downstream,CAST(:evidence AS JSONB))
              ON CONFLICT DO NOTHING
            """), topology)

        names, hydrolakes_ids = _canonical_name_index(connection)
        bridges = []
        for row in records:
            if row["source_name"] != "HydroLAKES":
                continue
            props = json.loads(row["properties"])
            entity_type = "reservoir" if row["feature_type"] == "reservoir_polygon" else "lake"
            entity_id = hydrolakes_ids.get(row["source_feature_id"])
            method = "STABLE_HYDROLAKES_ID"
            confidence = 1.0
            if entity_id is None and row["feature_name"]:
                candidates = names.get((entity_type, _name_key(row["feature_name"])), set())
                if len(candidates) == 1:
                    entity_id = next(iter(candidates))
                    method = "UNIQUE_EXACT_CANONICAL_NAME"
                    confidence = 0.98
            if entity_id:
                bridges.append({
                    "entity_id": entity_id, "reference_id": row["reference_feature_id"],
                    "method": method, "confidence": confidence,
                    "evidence": json.dumps({"source_name": "HydroLAKES",
                        "source_asset_id": row["source_asset_id"],
                        "source_feature_id": row["source_feature_id"],
                        "source_name_value": row["feature_name"]}, ensure_ascii=False),
                })
        connection.execute(text("DELETE FROM bridge_canonical_hydro_reference"))
        if bridges:
            connection.execute(text("""
              INSERT INTO bridge_canonical_hydro_reference(
                entity_id,reference_feature_id,relation_type,match_method,
                confidence,evidence,validation_status
              ) VALUES (:entity_id,:reference_id,'HAS_REFERENCE_GEOMETRY',:method,
                        :confidence,CAST(:evidence AS JSONB),'VALIDATED')
            """), bridges)

    database.dispose()
    graph = _publish_graph(records, topology, bridges) if publish_graph else {"state": "SKIPPED"}
    result = {
        "state": "PUBLISHED", "features": len(records), "feature_types": counts,
        "topology_edges": len(topology), "canonical_bridges": len(bridges),
        "inserted": sum(item["reference_feature_id"] not in existing for item in records),
        "updated": sum(existing.get(item["reference_feature_id"]) not in {None, item["content_checksum"]}
                       for item in records),
        "deleted": len(stale), "graph": graph,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def _publish_graph(records: list[dict[str, Any]], topology: list[dict[str, Any]],
                   bridges: list[dict[str, Any]]) -> dict[str, Any]:
    from backend.graph.client import GraphDBClient

    graph = "https://aiforenergy.kz/graph/hydro-reference"
    ontology = "https://aiforenergy.kz/ontology/"
    client = GraphDBClient()
    client.update(f"CLEAR GRAPH <{graph}>")
    triples = [
        f"<{BASIN_IRI}> a <{ontology}HydrologicalBasin> ; <{ontology}name> {json.dumps(BASIN_NAME)} ."
    ]
    for row in records:
        iri = f"https://aiforenergy.kz/id/hydro-reference/{row['reference_feature_id']}"
        triples.append(
            f"<{iri}> a <{ontology}HydroReferenceFeature> ; "
            f"<{ontology}featureType> {json.dumps(row['feature_type'])} ; "
            f"<{ontology}sourceFeatureId> {json.dumps(row['source_feature_id'])} ; "
            f"<{ontology}sourceAssetId> {json.dumps(row['source_asset_id'])} ; "
            f"<{ontology}IN_BASIN> <{BASIN_IRI}> ."
        )
    for item in topology:
        upstream = f"https://aiforenergy.kz/id/hydro-reference/{item['upstream']}"
        downstream = f"https://aiforenergy.kz/id/hydro-reference/{item['downstream']}"
        triples.append(f"<{upstream}> <{ontology}FLOWS_INTO> <{downstream}> .")
    for item in bridges:
        entity = f"https://aiforenergy.kz/id/entity/{item['entity_id']}"
        reference = f"https://aiforenergy.kz/id/hydro-reference/{item['reference_id']}"
        triples.append(f"<{entity}> <{ontology}HAS_REFERENCE_GEOMETRY> <{reference}> .")
    for start in range(0, len(triples), 400):
        client.update(f"INSERT DATA {{ GRAPH <{graph}> {{ {' '.join(triples[start:start + 400])} }} }}")
    rows = client.query(
        f"SELECT (COUNT(*) AS ?count) WHERE {{ GRAPH <{graph}> {{ ?s ?p ?o }} }}"
    )
    actual_triples = int(rows[0]["count"]["value"]) if rows else 0
    return {
        "state": "PUBLISHED",
        "statements_submitted": len(triples),
        "triples": actual_triples,
        "graph": graph,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--publish-graph", action="store_true")
    args = parser.parse_args()
    print(json.dumps(load(apply=args.apply, publish_graph=args.publish_graph), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
