"""Publish a compact, source-backed OSM-to-HydroRIVERS name index.

The expensive geometry overlap is a release-build operation. Runtime map
requests then apply the reviewed exact HydroRIVERS IDs in linear time.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.analytics import hydro_service  # noqa: E402


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_publication() -> dict:
    rows = hydro_service._load_national_reference_rows()
    named_features = hydro_service._load_named_osm_features()
    enriched = hydro_service._enrich_river_names_from_osm(rows, named_features)
    links = {
        str(row["source_feature_id"]): {
            "feature_name": str(row["feature_name"]),
            "name_source_feature_id": str(row.get("name_source_feature_id") or ""),
        }
        for row in enriched
        if row.get("name_evidence") == "OPENSTREETMAP_GEOMETRY_MATCH"
        and row.get("source_feature_id")
        and row.get("feature_name")
    }
    source = hydro_service.OSM_NAMED_HYDROGRAPHY_PUBLICATION
    return {
        "schema": "ai-su-osm-hydrorivers-name-links/v1",
        "metadata": {
            "created_at": datetime.now(timezone.utc).isoformat(),
            "review_status": "SOURCE_PUBLISHED",
            "method": "OSM_LINE_BUFFER_OVERLAP_AT_LEAST_25_PERCENT",
            "source_name": "OpenStreetMap named Kazakhstan hydrography",
            "source_sha256": _sha256(source),
            "source_feature_count": len(named_features),
            "hydrorivers_feature_count": sum(
                hydro_service._feature_type(row) == "river_reach" for row in rows
            ),
            "linked_reach_count": len(links),
        },
        "links": dict(sorted(links.items())),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    parser.add_argument(
        "--output",
        type=Path,
        default=hydro_service.OSM_HYDRORIVERS_NAME_LINKS_PUBLICATION,
    )
    args = parser.parse_args()
    publication = build_publication()
    if args.apply:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(publication, ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8",
        )
    print(json.dumps({
        "apply": args.apply,
        "output": str(args.output),
        **publication["metadata"],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
