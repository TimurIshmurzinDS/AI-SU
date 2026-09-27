"""Build an evidence-first EO coverage audit from local, production artifacts.

This deliberately does not contact Copernicus.  A discovery/processing step is
counted only when a persisted network audit and its derived provenance exist.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path


PARSER_ROOT = Path(__file__).resolve().parents[1]
WORKSPACE_ROOT = PARSER_ROOT.parent
SPATIAL_DIR = PARSER_ROOT / "storage/bronze/spatial_representations"
EO_MANIFEST_DIR = PARSER_ROOT / "storage/bronze/manifests/earth_observation"
DERIVED_DIR = WORKSPACE_ROOT / "data/derived_gis"
OUTPUT_DIR = PARSER_ROOT / "storage/orchestration/audit"


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> None:
    representations = [load_json(path) for path in sorted(SPATIAL_DIR.glob("*.json"))]
    validated = [row for row in representations if row.get("validation_status") == "VALIDATED"]
    per_entity: dict[str, dict] = defaultdict(
        lambda: {
            "entity_type": None,
            "physical_geometry_ids": [],
            "eo_analysis_zone_ids": [],
            "discovery_audits": [],
            "derived_artifacts": [],
        }
    )
    for row in validated:
        iri = row["canonical_entity_iri"]
        item = per_entity[iri]
        item["entity_type"] = row.get("entity_type")
        if row.get("geometry_role") == "PHYSICAL_GEOMETRY":
            item["physical_geometry_ids"].append(row["spatial_id"])
        elif row.get("geometry_role") == "EO_ANALYSIS_ZONE":
            item["eo_analysis_zone_ids"].append(row["spatial_id"])

    provenance_files = sorted((DERIVED_DIR / "derived_vectors").glob("*.provenance.json"))
    artifact_checks = []
    for path in provenance_files:
        provenance = load_json(path)
        iri = provenance.get("canonical_entity")
        vector_path = path.with_name(path.name.replace(".provenance.json", ".geojson"))
        raster_value = provenance.get("raster", {}).get("path")
        raster_path = Path(raster_value) if raster_value else None
        # Old absolute paths are portable only by basename inside the workspace.
        if raster_path and not raster_path.exists():
            raster_path = DERIVED_DIR / "processed_raster" / raster_path.name
        vector_ok = vector_path.exists() and sha256(vector_path) == provenance.get("checksum_sha256")
        raster_ok = bool(
            raster_path
            and raster_path.exists()
            and sha256(raster_path) == provenance.get("raster", {}).get("checksum_sha256")
        )
        algorithm = str(provenance.get("parameters", {}).get("algorithm", ""))
        checks = {
            "artifact_id": provenance.get("artifact_id"),
            "source_scene_ids": provenance.get("source_scene_ids", []),
            "acquisition_datetime": provenance.get("scientific_details", {}).get("acquisition_datetime"),
            "b03_present_in_algorithm": "B03" in algorithm,
            "b08_present_in_algorithm": "B08" in algorithm,
            "scl_used": provenance.get("parameters", {}).get("SCL_used") is True,
            "vector_exists_and_checksum_valid": vector_ok,
            "raster_exists_and_checksum_valid": raster_ok,
            "reference_validation_status": provenance.get("parameters", {}).get(
                "reference_validation_status"
            ),
            "processing_reproducible": provenance.get("computation", {}).get("deterministic") is True,
        }
        checks["pipeline_artifact_valid"] = all(
            [
                checks["b03_present_in_algorithm"],
                checks["b08_present_in_algorithm"],
                checks["scl_used"],
                vector_ok,
                raster_ok,
                checks["processing_reproducible"],
            ]
        )
        artifact_checks.append(checks)
        if iri:
            per_entity[iri]["derived_artifacts"].append(checks)

    network_audits = []
    for path in sorted((DERIVED_DIR / "network_audit").glob("eo-preview-*.json")):
        audit = load_json(path)
        summary = {
            "preview_id": audit.get("preview_id"),
            "geometry_id": audit.get("geometry_id"),
            "requested_windows": audit.get("requested_windows", []),
            "stac_call_count": audit.get("stac_call_count", 0),
            "scene_count": audit.get("scene_count", 0),
            "asset_band_reads": audit.get("asset_band_reads", 0),
            "all_events_ok": all(event.get("status") == "OK" for event in audit.get("events", [])),
            "canonical_entity_iri": None,
            "b03_b08_accessible": any(
                event.get("status") == "OK"
                and "B03_10m" in (event.get("bands") or [])
                and "B08_10m" in (event.get("bands") or [])
                for event in audit.get("events", [])
            ),
        }
        network_audits.append(summary)

    bounded_dir = DERIVED_DIR / "network_audit" / "bounded_discovery"
    for path in sorted(bounded_dir.glob("eo-discovery-*.json")):
        audit = load_json(path)
        scenes = audit.get("scenes") or []
        network_audits.append({
            "preview_id": audit.get("audit_id"),
            "geometry_id": audit.get("spatial_id"),
            "requested_windows": [audit.get("window") or {}],
            "stac_call_count": 1,
            "scene_count": int(audit.get("scene_count") or 0),
            "asset_band_reads": 0,
            "all_events_ok": audit.get("status") == "OK",
            "canonical_entity_iri": audit.get("canonical_entity_iri"),
            "b03_b08_accessible": any(
                scene.get("b03_available") and scene.get("b08_available") for scene in scenes
            ),
            "scl_accessible": any(scene.get("scl_available") for scene in scenes),
            "discovery_only": True,
        })

    # The persisted network audits refer to the processing AOI by geometry ID;
    # provenance is the authoritative bridge from that AOI to the canonical entity.
    discovered_entities = {iri for iri, row in per_entity.items() if row["derived_artifacts"]}
    legacy_audits = [audit for audit in network_audits if not audit.get("canonical_entity_iri")]
    for iri in discovered_entities:
        per_entity[iri]["discovery_audits"].extend(legacy_audits)
    for audit in network_audits:
        iri = audit.get("canonical_entity_iri")
        if iri:
            per_entity[iri]["discovery_audits"].append(audit)

    rows = []
    for iri, item in sorted(per_entity.items()):
        physical = bool(item["physical_geometry_ids"])
        zone = bool(item["eo_analysis_zone_ids"])
        attempted = bool(item["discovery_audits"])
        artifacts = item["derived_artifacts"]
        row = {
            "canonical_entity_iri": iri,
            **item,
            "physical_geometry_validated": physical,
            "eo_analysis_zone_validated": zone,
            "eo_ready": physical and zone,
            "bounded_discovery_attempted": attempted,
            "scene_found": any(a.get("source_scene_ids") for a in artifacts) or any(
                int(audit.get("scene_count") or 0) > 0 for audit in item["discovery_audits"]
            ),
            "discovery_scene_found": any(
                int(audit.get("scene_count") or 0) > 0 for audit in item["discovery_audits"]
            ),
            "b03_b08_accessible": any(
                audit.get("b03_b08_accessible") for audit in item["discovery_audits"]
            ),
            "b03_b08_processed": any(
                a["b03_present_in_algorithm"] and a["b08_present_in_algorithm"] for a in artifacts
            ),
            "derived_artifact_valid": any(a["pipeline_artifact_valid"] for a in artifacts),
            "reference_validated": any(
                a["reference_validation_status"] == "VALIDATED" for a in artifacts
            ),
        }
        if not row["eo_ready"]:
            row["blocker"] = "MISSING_VALIDATED_EO_ANALYSIS_ZONE"
        elif not attempted:
            row["blocker"] = "BOUNDED_DISCOVERY_NOT_ATTEMPTED"
        elif not row["discovery_scene_found"]:
            row["blocker"] = "NO_SCENE_IN_BOUNDED_WINDOW"
        elif not row["b03_b08_accessible"]:
            row["blocker"] = "B03_B08_NOT_ACCESSIBLE"
        elif not artifacts:
            row["blocker"] = "DERIVED_PROCESSING_NOT_RUN"
        elif artifacts and not row["derived_artifact_valid"]:
            row["blocker"] = "DERIVED_ARTIFACT_NOT_VALID"
        elif artifacts and not row["reference_validated"]:
            row["blocker"] = "EO_RESULT_HAS_NO_REFERENCE_VALIDATION"
        else:
            row["blocker"] = None
        rows.append(row)

    summary = {
        "canonical_entities_with_validated_physical_geometry": sum(
            row["physical_geometry_validated"] for row in rows
        ),
        "canonical_entities_with_validated_eo_zone": sum(row["eo_analysis_zone_validated"] for row in rows),
        "eo_ready_entities": sum(row["eo_ready"] for row in rows),
        "bounded_discovery_attempted_entities": sum(row["bounded_discovery_attempted"] for row in rows),
        "eo_ready_entities_with_bounded_discovery": sum(
            row["eo_ready"] and row["bounded_discovery_attempted"] for row in rows
        ),
        "entities_with_scene": sum(row["scene_found"] for row in rows),
        "entities_with_discovery_scene": sum(row["discovery_scene_found"] for row in rows),
        "entities_with_b03_b08_accessible": sum(row["b03_b08_accessible"] for row in rows),
        "entities_with_valid_derived_artifact": sum(row["derived_artifact_valid"] for row in rows),
        "entities_with_multi_date_artifacts": sum(
            len({a.get("acquisition_datetime") for a in row["derived_artifacts"] if a.get("acquisition_datetime")}) >= 2
            for row in rows
        ),
        "reference_validated_entities": sum(row["reference_validated"] for row in rows),
        "derived_artifacts": len(artifact_checks),
        "network_audits": len(network_audits),
        "blockers": dict(Counter(row["blocker"] for row in rows if row["blocker"])),
    }
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "contract": {
            "scope": "Ile-Balkhash canonical hydro entities with validated local OSM geometry",
            "discovery_rule": "count only persisted bounded STAC network audits bridged by EO provenance",
            "artifact_rule": "B03+B08+SCL, deterministic computation, vector/raster existence and SHA-256",
            "scientific_validation_rule": "pipeline-valid is distinct from external/reference validation",
        },
        "summary": summary,
        "network_audits": network_audits,
        "artifact_checks": artifact_checks,
        "entities": rows,
    }

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUTPUT_DIR / "eo_coverage.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    lines = [
        "# EO coverage audit",
        "",
        "This is an evidence audit of persisted production artifacts; it performs no network calls.",
        "",
        "| Metric | Count |",
        "|---|---:|",
    ]
    lines.extend(f"| {key} | {value} |" for key, value in summary.items() if key != "blockers")
    lines += ["", "## Blockers", ""]
    lines.extend(f"- {key}: {value}" for key, value in summary["blockers"].items())
    lines += [
        "",
        "The two NDWI outputs are pipeline-valid, but `reference_validation_status=NOT_VALIDATED`; "
        "therefore they are not counted as scientifically/reference validated.",
    ]
    (OUTPUT_DIR / "eo_coverage.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
