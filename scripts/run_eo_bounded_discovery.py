"""Run one bounded public CDSE STAC discovery request per validated EO zone."""

from __future__ import annotations

import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx
from shapely.geometry import mapping, shape


ROOT = Path(__file__).resolve().parents[1]
SPATIAL = ROOT / "AI-For-Energy-parser/storage/bronze/spatial_representations"
OUTPUT = ROOT / "data/derived_gis/network_audit/bounded_discovery"
STAC = "https://stac.dataspace.copernicus.eu/v1/search"
WINDOW = ("2026-08-01", "2026-08-31")


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> None:
    zones = []
    for path in sorted(SPATIAL.glob("*.json")):
        row = load(path)
        if row.get("validation_status") == "VALIDATED" and row.get("geometry_role") == "EO_ANALYSIS_ZONE":
            zones.append(row)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    counts = {"requested": len(zones), "success": 0, "failed": 0, "with_scene": 0,
              "with_b03_b08": 0, "with_scl": 0}
    with httpx.Client(timeout=45) as client:
        for row in zones:
            iri = row["canonical_entity_iri"]
            identity = f"{iri}|{row['spatial_id']}|{WINDOW[0]}|{WINDOW[1]}"
            audit_id = "eo-discovery-" + hashlib.sha256(identity.encode()).hexdigest()[:24]
            output_path = OUTPUT / f"{audit_id}.json"
            if output_path.is_file():
                existing = load(output_path)
                if existing.get("status") == "OK":
                    scenes = existing.get("scenes") or []
                    counts["success"] += 1
                    counts["with_scene"] += bool(scenes)
                    counts["with_b03_b08"] += any(
                        s.get("b03_available") and s.get("b08_available") for s in scenes
                    )
                    counts["with_scl"] += any(s.get("scl_available") for s in scenes)
                    continue
            time.sleep(0.75)
            started = time.monotonic()
            audit = {
                "audit_id": audit_id,
                "provider": "copernicus_dataspace",
                "endpoint": STAC,
                "canonical_entity_iri": iri,
                "spatial_id": row["spatial_id"],
                "geometry_role": row["geometry_role"],
                "window": {"start": WINDOW[0], "end": WINDOW[1]},
                "limit": 2,
                "search_geometry_method": "topology-preserving simplify 0.0005 degrees",
                "attempted_at": datetime.now(timezone.utc).isoformat(),
            }
            try:
                response = client.post(
                    STAC,
                    json={
                        "collections": ["sentinel-2-l2a"],
                        "intersects": mapping(shape(row["geometry"]).simplify(0.0005, preserve_topology=True)),
                        "datetime": f"{WINDOW[0]}T00:00:00Z/{WINDOW[1]}T23:59:59Z",
                        "limit": 2,
                    },
                )
                response.raise_for_status()
                features = response.json().get("features") or []
                scenes = []
                for feature in features:
                    assets = feature.get("assets") or {}
                    keys = sorted(assets)
                    scenes.append({
                        "scene_id": feature.get("id"),
                        "datetime": (feature.get("properties") or {}).get("datetime"),
                        "cloud_cover": (feature.get("properties") or {}).get("eo:cloud_cover"),
                        "asset_keys": keys,
                        "b03_available": "B03_10m" in assets,
                        "b08_available": "B08_10m" in assets,
                        "scl_available": "SCL_20m" in assets,
                    })
                audit.update({
                    "status": "OK",
                    "http_status": response.status_code,
                    "scene_count": len(scenes),
                    "scenes": scenes,
                })
                counts["success"] += 1
                counts["with_scene"] += bool(scenes)
                counts["with_b03_b08"] += any(s["b03_available"] and s["b08_available"] for s in scenes)
                counts["with_scl"] += any(s["scl_available"] for s in scenes)
            except Exception as exc:  # persisted evidence is more useful than aborting the batch
                audit.update({"status": "FAILED", "error_type": type(exc).__name__, "error": str(exc)[:500]})
                counts["failed"] += 1
            audit["latency_ms"] = round((time.monotonic() - started) * 1000)
            output_path.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "window": {"start": WINDOW[0], "end": WINDOW[1]},
        **counts,
    }
    (OUTPUT / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
