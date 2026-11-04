"""Harvest source-backed named Kazakhstan waterways from OpenStreetMap.

The publication is intentionally separate from HydroRIVERS.  It supplies
names and source geometry for evidence-based spatial linkage; it never
replaces HydroRIVERS discharge or topology fields.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx


SOURCE_NAME = "OpenStreetMap named Kazakhstan hydrography"
OVERPASS_ENDPOINTS = (
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://overpass-api.de/api/interpreter",
)
BBOXES = (
    (40.5, 46.4, 45.5, 57.0), (45.5, 46.4, 50.5, 57.0), (50.5, 46.4, 55.6, 57.0),
    (40.5, 57.0, 45.5, 67.0), (45.5, 57.0, 50.5, 67.0), (50.5, 57.0, 55.6, 67.0),
    (40.5, 67.0, 45.5, 77.0), (45.5, 67.0, 50.5, 77.0), (50.5, 67.0, 55.6, 77.0),
    (40.5, 77.0, 45.5, 87.5), (45.5, 77.0, 50.5, 87.5), (50.5, 77.0, 55.6, 87.5),
)
BALKHASH_ALAKOL_BBOXES = (BBOXES[6], BBOXES[7], BBOXES[9], BBOXES[10])
PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RAW_ROOT = PROJECT_ROOT / "AI-For-Energy-parser" / "storage" / "raw" / "osm_named_hydrography"
DEFAULT_PUBLICATION = PROJECT_ROOT / "backend" / "resources" / "kazakhstan-osm-named-hydrography.geojson"


def query(bbox: tuple[float, float, float, float]) -> str:
    bounds = ",".join(str(value) for value in bbox)
    return f'''[out:json][timeout:240];(
way["waterway"~"^(river|stream|canal)$"]["name"]({bounds});
relation["type"="waterway"]["waterway"~"^(river|stream|canal)$"]["name"]({bounds});
);out geom qt;'''


def _line(coordinates: Any) -> list[list[float]] | None:
    if not isinstance(coordinates, list):
        return None
    line = []
    for point in coordinates:
        try:
            line.append([float(point["lon"]), float(point["lat"])])
        except (KeyError, TypeError, ValueError):
            continue
    return line if len(line) >= 2 else None


def element_feature(element: dict[str, Any]) -> dict[str, Any] | None:
    tags = element.get("tags") or {}
    name = str(tags.get("name:ru") or tags.get("name") or tags.get("name:kk") or "").strip()
    kind = str(tags.get("waterway") or "").strip().casefold()
    element_type = str(element.get("type") or "")
    element_id = element.get("id")
    if not name or kind not in {"river", "stream", "canal"} or element_id is None:
        return None
    if element_type == "way":
        line = _line(element.get("geometry"))
        geometry = {"type": "LineString", "coordinates": line} if line else None
    elif element_type == "relation":
        lines = [
            line for member in (element.get("members") or [])
            if member.get("type") == "way"
            and (line := _line(member.get("geometry"))) is not None
        ]
        geometry = {"type": "MultiLineString", "coordinates": lines} if lines else None
    else:
        geometry = None
    if geometry is None:
        return None
    osm_ref = f"{element_type}/{element_id}"
    return {
        "type": "Feature",
        "id": osm_ref,
        "geometry": geometry,
        "properties": {
            "name": name,
            "name_ru": tags.get("name:ru"),
            "name_kk": tags.get("name:kk"),
            "name_en": tags.get("name:en"),
            "waterway": kind,
            "osm_ref": osm_ref,
            "source_url": f"https://www.openstreetmap.org/{osm_ref}",
        },
    }


def _fetch(payload: str) -> tuple[bytes, str]:
    failures = []
    for endpoint in OVERPASS_ENDPOINTS:
        try:
            response = httpx.post(
                endpoint,
                data={"data": payload},
                headers={"User-Agent": "AI-SU/1.0 national-hydrography"},
                timeout=300.0,
            )
            response.raise_for_status()
            parsed = response.json()
            if not isinstance(parsed.get("elements"), list):
                raise ValueError("Overpass response has no elements")
            return response.content, endpoint
        except Exception as exc:  # pragma: no cover - exercised against live providers
            failures.append(f"{endpoint}: {type(exc).__name__}: {exc}")
    raise RuntimeError("All Overpass endpoints failed: " + " | ".join(failures))


def harvest(
    *,
    apply: bool,
    bboxes: tuple[tuple[float, float, float, float], ...] = BBOXES,
    scope_id: str = "KAZAKHSTAN",
    raw_root: Path = DEFAULT_RAW_ROOT,
    publication_path: Path = DEFAULT_PUBLICATION,
) -> dict[str, Any]:
    retrieved_at = datetime.now(timezone.utc).isoformat()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    features: dict[str, dict[str, Any]] = {}
    snapshots = []
    providers = []
    for index, bbox in enumerate(bboxes, start=1):
        body, provider = _fetch(query(bbox))
        digest = hashlib.sha256(body).hexdigest()
        snapshot = raw_root / stamp / f"tile_{index:02d}_{digest[:12]}.json"
        snapshots.append(str(snapshot))
        providers.append(provider)
        if apply:
            snapshot.parent.mkdir(parents=True, exist_ok=True)
            snapshot.write_bytes(body)
        payload = json.loads(body)
        for element in payload.get("elements") or []:
            feature = element_feature(element)
            if feature:
                features[str(feature["id"])] = feature
    ordered = [features[key] for key in sorted(features)]
    publication = {
        "type": "FeatureCollection",
        "metadata": {
            "country_code": "KZ",
            "source_name": SOURCE_NAME,
            "source_url": "https://www.openstreetmap.org",
            "retrieved_at": retrieved_at,
            "review_status": "SOURCE_PUBLISHED",
            "geometry_semantics": "NAMED_OSM_WATERWAY_GEOMETRY",
            "scope_id": scope_id,
            "coverage_status": (
                "NATIONAL_TILED_SCOPE" if scope_id == "KAZAKHSTAN"
                else "REGIONAL_PRIORITY_SCOPE"
            ),
            "tile_count": len(bboxes),
            "feature_count": len(ordered),
            "providers": sorted(set(providers)),
        },
        "features": ordered,
    }
    if apply:
        publication_path.parent.mkdir(parents=True, exist_ok=True)
        publication_path.write_text(
            json.dumps(publication, ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8",
        )
    return {
        "apply": apply,
        "features": len(ordered),
        "tiles": len(bboxes),
        "scope_id": scope_id,
        "publication": str(publication_path),
        "snapshots": snapshots,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--publication", type=Path, default=DEFAULT_PUBLICATION)
    parser.add_argument(
        "--scope", choices=("national", "balkhash-alakol"), default="national"
    )
    args = parser.parse_args()
    bboxes = BALKHASH_ALAKOL_BBOXES if args.scope == "balkhash-alakol" else BBOXES
    scope_id = "BALKHASH_ALAKOL" if args.scope == "balkhash-alakol" else "KAZAKHSTAN"
    print(json.dumps(harvest(
        apply=args.apply,
        bboxes=bboxes,
        scope_id=scope_id,
        publication_path=args.publication,
    ), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
