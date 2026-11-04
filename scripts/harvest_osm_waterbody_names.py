"""Match published OSM water polygons to HydroLAKES, prioritising Ile-Balkhash."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import httpx
from shapely.geometry import LineString, Polygon, shape
from shapely.ops import polygonize, unary_union
from shapely.strtree import STRtree

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

BBOXES = ((40.5, 72, 44.5, 78), (44.5, 72, 49, 78),
          (40.5, 78, 44.5, 85), (44.5, 78, 49, 85),
          (51.5, 69.9, 51.9, 70.5))
OUTPUT = ROOT / "backend/resources/kazakhstan-osm-hydrolakes-name-links.json"


def water_polygon(element: dict):
    def coordinates(points):
        return [(float(p["lon"]), float(p["lat"])) for p in points or []]
    if element.get("type") == "way":
        ring = coordinates(element.get("geometry"))
        if len(ring) < 4 or ring[0] != ring[-1]:
            return None
        result = Polygon(ring)
    else:
        outer, inner = [], []
        for member in element.get("members", []):
            line = coordinates(member.get("geometry"))
            if len(line) >= 2:
                (inner if member.get("role") == "inner" else outer).append(LineString(line))
        result = unary_union(list(polygonize(unary_union(outer))))
        if inner:
            result = result.difference(unary_union(list(polygonize(unary_union(inner)))))
    if not result.is_valid:
        result = result.buffer(0)
    return result if not result.is_empty and result.geom_type in {"Polygon", "MultiPolygon"} else None


def match_waterbody_names(rows, elements):
    candidates = []
    for element in elements:
        tags = element.get("tags", {})
        name = str(tags.get("name:ru") or tags.get("name") or tags.get("name:kk") or "").strip()
        if not name:
            continue
        geometry = water_polygon(element)
        if geometry is not None:
            candidates.append((geometry, element, name))
    if not candidates:
        return {}
    tree = STRtree([item[0] for item in candidates])
    links = {}
    for row in rows:
        if str(row.get("feature_type", "")).lower() not in {"lake_polygon", "reservoir_polygon"}:
            continue
        target = shape(row["geometry_json"])
        if not target.is_valid:
            target = target.buffer(0)
        matches = []
        for index in tree.query(target):
            polygon, element, name = candidates[int(index)]
            union_area = polygon.union(target).area
            overlap = polygon.intersection(target).area / union_area if union_area else 0
            if overlap >= .5:
                matches.append((overlap, f"{element['type']}/{element['id']}", name, element))
        if not matches:
            continue
        matches.sort(key=lambda item: (-item[0], item[1]))
        score, osm_ref, name, element = matches[0]
        links[str(row["source_feature_id"])] = {
            "feature_name": name, "name_source_feature_id": osm_ref,
            "name_ru": element.get("tags", {}).get("name:ru"),
            "name_kk": element.get("tags", {}).get("name:kk"),
            "name_en": element.get("tags", {}).get("name:en"),
            "source_url": f"https://www.openstreetmap.org/{osm_ref}",
            "intersection_over_union": round(score, 5),
        }
    return links


def fetch_tile(bbox):
    query = '[out:json][timeout:90];(way["natural"="water"]["name"](%s);relation["natural"="water"]["name"](%s););out geom;' % (
        ",".join(map(str, bbox)), ",".join(map(str, bbox)))
    for endpoint in ("https://overpass.kumi.systems/api/interpreter", "https://overpass-api.de/api/interpreter", "https://overpass.private.coffee/api/interpreter"):
        try:
            response = httpx.post(endpoint, data={"data": query}, timeout=100,
                                  headers={"User-Agent": "AI-SU/1.0 waterbody-name-evidence"})
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload.get("elements"), list):
                raise ValueError("Incomplete Overpass response")
            return response.content, endpoint
        except (httpx.HTTPError, ValueError):
            continue
    raise RuntimeError(f"No Overpass provider returned tile {bbox}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if not args.apply:
        print(json.dumps({"scope": "ILE_BALKHASH_PRIORITY", "tiles": len(BBOXES), "apply": False}))
        return
    from backend.analytics import hydro_service
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    raw_root = ROOT / "AI-For-Energy-parser/storage/raw/osm_waterbody_names" / stamp
    raw_root.mkdir(parents=True, exist_ok=True)
    elements = {}
    sources = []
    with ThreadPoolExecutor(max_workers=2) as pool:
        for index, (body, endpoint) in enumerate(pool.map(fetch_tile, BBOXES), 1):
            digest = hashlib.sha256(body).hexdigest()
            (raw_root / f"tile-{index}-{digest[:12]}.json").write_bytes(body)
            sources.append({"endpoint": endpoint, "sha256": digest, "bbox": BBOXES[index - 1]})
            for element in json.loads(body)["elements"]:
                elements[(element["type"], element["id"])] = element
            print(json.dumps({"tile": index, "elements": len(elements)}), flush=True)
    rows = hydro_service._load_national_reference_rows()
    links = match_waterbody_names(rows, elements.values())
    publication = {"schema": "ai-su-osm-hydrolakes-name-links/v1",
        "metadata": {"created_at": datetime.now(timezone.utc).isoformat(), "review_status": "SOURCE_PUBLISHED",
            "scope": "ILE_BALKHASH_PRIORITY", "method": "POLYGON_INTERSECTION_OVER_UNION_AT_LEAST_50_PERCENT",
            "osm_feature_count": len(elements), "linked_waterbody_count": len(links), "sources": sources},
        "links": links}
    OUTPUT.write_text(json.dumps(publication, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(json.dumps({"status": "PASS", "linked_waterbodies": len(links), "output": str(OUTPUT)}), flush=True)


if __name__ == "__main__":
    main()
