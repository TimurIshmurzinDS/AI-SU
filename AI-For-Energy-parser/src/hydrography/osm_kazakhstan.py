"""Evidence-backed Kazakhstan hydro-object registry from OpenStreetMap Overpass.

The importer keeps every downloaded JSON response in the raw data lake, then
projects only named objects with valid WGS84 coordinates into the canonical
entity registry. It creates explicit LOCATED_IN Kazakhstan assertions. It does
not invent river-flow topology from proximity.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

import httpx

from src.canonical.entity_registry import EntityRegistry
from src.canonical.relations import CanonicalAssertion, CanonicalRelation
from src.semantics.ids import relation_id
from src.semantics.store import SemanticStore


SOURCE_NAME = "openstreetmap-kazakhstan-hydro"
OVERPASS_ENDPOINTS = (
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://overpass-api.de/api/interpreter",
)
COUNTRY_NAME = "Kazakhstan"
ASSERTION_NAMESPACE = uuid.UUID("10d1b233-d047-4cd6-8505-a6ef879b2ae7")
BBOXES = (
    (40.5, 46.4, 45.5, 57.0),
    (45.5, 46.4, 50.5, 57.0),
    (50.5, 46.4, 55.6, 57.0),
    (40.5, 57.0, 45.5, 67.0),
    (45.5, 57.0, 50.5, 67.0),
    (50.5, 57.0, 55.6, 67.0),
    (40.5, 67.0, 45.5, 77.0),
    (45.5, 67.0, 50.5, 77.0),
    (50.5, 67.0, 55.6, 77.0),
    (40.5, 77.0, 45.5, 87.5),
    (45.5, 77.0, 50.5, 87.5),
    (50.5, 77.0, 55.6, 87.5),
)


def _query(bbox: tuple[float, float, float, float]) -> str:
    bounds = ",".join(str(value) for value in bbox)
    return f"""[out:json][timeout:180];(
way[\"waterway\"=\"river\"][\"name\"]({bounds});
relation[\"waterway\"=\"river\"][\"name\"]({bounds});
nwr[\"water\"~\"^(lake|reservoir)$\"][\"name\"]({bounds});
);out 10000 center tags qt;"""


def _fetch(query: str) -> bytes:
    errors = []
    for endpoint in OVERPASS_ENDPOINTS:
        try:
            response = httpx.post(
                endpoint,
                data={"data": query},
                headers={"User-Agent": "AI-For-Energy/1.0 hydro-registry"},
                timeout=180.0,
            )
            response.raise_for_status()
            return response.content
        except Exception as exc:
            errors.append(f"{endpoint}: {exc}")
    raise RuntimeError("All Overpass endpoints failed: " + " | ".join(errors))


def _coordinates(item: dict) -> tuple[float, float] | None:
    point = item.get("center") or item
    try:
        lat, lon = float(point["lat"]), float(point["lon"])
    except (KeyError, TypeError, ValueError):
        return None
    if 40.0 <= lat <= 56.0 and 46.0 <= lon <= 88.0:
        return lat, lon
    return None


def _entity_type(tags: dict) -> str | None:
    water = str(tags.get("water") or "").lower()
    if water == "reservoir" or tags.get("landuse") == "reservoir":
        return "reservoir"
    if water == "lake" or tags.get("natural") == "water":
        return "lake"
    if tags.get("waterway") == "river":
        return "river"
    return None


def harvest(*, apply: bool, raw_root: Path = Path("storage/raw/osm_hydrography")) -> dict:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    registry = EntityRegistry()
    store = SemanticStore()
    relations = {item.relation_id: item for item in store.load_relations()}
    assertions = {item.assertion_id: item for item in store.load_assertions()}
    seen: set[tuple[str, str]] = set()
    counts = {"river": 0, "lake": 0, "reservoir": 0}
    snapshots = []

    country, _ = registry.get_or_create(
        raw_name=COUNTRY_NAME,
        entity_type="country",
        region=None,
        asset_id=f"source:{SOURCE_NAME}:country",
        source_name=SOURCE_NAME,
        evidence_ids=[],
        metadata_updates={"iso_code": "KZ", "source_backed": True},
    )

    for index, bbox in enumerate(BBOXES, start=1):
        body = _fetch(_query(bbox))
        digest = hashlib.sha256(body).hexdigest()
        raw_path = raw_root / stamp / f"tile_{index:02d}_{digest[:12]}.json"
        snapshots.append(str(raw_path))
        if apply:
            raw_path.parent.mkdir(parents=True, exist_ok=True)
            raw_path.write_bytes(body)
        payload = json.loads(body)
        for item in payload.get("elements", []):
            tags = item.get("tags") or {}
            name = str(tags.get("name:en") or tags.get("name:ru") or tags.get("name") or "").strip()
            entity_type = _entity_type(tags)
            coordinate = _coordinates(item)
            if not name or not entity_type or not coordinate:
                continue
            key = (entity_type, " ".join(name.casefold().split()))
            if key in seen:
                continue
            seen.add(key)
            lat, lon = coordinate
            osm_ref = f"{item.get('type')}/{item.get('id')}"
            source_url = f"https://www.openstreetmap.org/{osm_ref}"
            entity, _ = registry.get_or_create(
                raw_name=name,
                entity_type=entity_type,
                region=COUNTRY_NAME,
                asset_id=f"osm:{osm_ref}",
                source_name=SOURCE_NAME,
                evidence_ids=[],
                metadata_updates={
                    "latitude": lat,
                    "longitude": lon,
                    "coordinate_crs": "EPSG:4326",
                    "location_accuracy": "osm_geometry_center",
                    "country": COUNTRY_NAME,
                    "osm_ref": osm_ref,
                    "source_url": source_url,
                    "source_snapshot_sha256": digest,
                    "source_backed": True,
                },
            )
            rid = relation_id(
                subject_entity_id=entity.entity_id,
                predicate="LOCATED_IN",
                object_entity_id=country.entity_id,
            )
            relations[rid] = CanonicalRelation(
                relation_id=rid,
                subject_entity_id=entity.entity_id,
                predicate="LOCATED_IN",
                object_entity_id=country.entity_id,
                status="ACTIVE",
                metadata={"source_name": SOURCE_NAME, "explicit_country_scope": True},
            )
            aid = "assert_" + uuid.uuid5(ASSERTION_NAMESPACE, rid + "|" + osm_ref).hex
            assertions[aid] = CanonicalAssertion(
                assertion_id=aid,
                relation_id=rid,
                asset_id=f"osm:{osm_ref}",
                source_name=SOURCE_NAME,
                evidence_ids=[],
                confidence=1.0,
                extraction_method="osm_country_boundary_query",
                source_text=f"Named {entity_type} returned by the Kazakhstan-bounded OSM query.",
                metadata={"source_url": source_url, "snapshot_sha256": digest},
            )
            counts[entity_type] += 1

    result = {
        "apply": apply,
        "source": SOURCE_NAME,
        "snapshots": snapshots,
        "objects": sum(counts.values()),
        "counts": counts,
        "relations_total": len(relations),
        "assertions_total": len(assertions),
    }
    if apply:
        registry.save()
        store.save(
            relations=list(relations.values()),
            assertions=list(assertions.values()),
            stats={"operation": "osm_kazakhstan_hydro_import", **result},
        )
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    print(json.dumps(harvest(apply=args.apply), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
