"""Finalize checksums and hand-off instructions after snapshot verification."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "release" / "staging" / "hf-dataset"
SNAPSHOT = OUT / "deployment_snapshot"
SNAPSHOT_MANIFEST = SNAPSHOT / "ai-energy-deployment-snapshot.json"
MANIFEST = OUT / "manifest.json"


def sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--package", type=Path, default=ROOT / "release" / "staging" / "hf-dataset")
    parser.add_argument(
        "--asset-root", type=Path, default=ROOT,
        help="Repository containing private/generated runtime assets (defaults to source root)",
    )
    parser.add_argument(
        "--source-bundle", type=Path,
        help="Optional source ZIP from the exact release revision",
    )
    args = parser.parse_args()
    OUT = args.package.resolve()
    SNAPSHOT = OUT / "deployment_snapshot"
    SNAPSHOT_MANIFEST = SNAPSHOT / "ai-energy-deployment-snapshot.json"
    MANIFEST = OUT / "manifest.json"
    asset_root = args.asset_root.resolve()
    snapshot = json.loads(SNAPSHOT_MANIFEST.read_text(encoding="utf-8"))
    if snapshot.get("restore_verification") != "VERIFIED":
        raise SystemExit("Deployment snapshot restore is not VERIFIED.")

    script_names = (
        "restore_deployment_snapshot.ps1",
        "restore_deployment_snapshot.sh",
        "install_windows.ps1",
        "install_ubuntu.sh",
        "build_qgis_project.ps1",
        "build_qgis_project.sh",
        "up.ps1",
        "up.sh",
        "down.ps1",
        "down.sh",
        "smoke_container_release.ps1",
        "smoke_container_release.sh",
    )
    for name in script_names:
        target = SNAPSHOT / name
        shutil.copy2(ROOT / "scripts" / name, target)

    runtime_sources = {
        asset_root / "qgis" / "data" / "generated": SNAPSHOT / "gis" / "qgis-data",
        asset_root / "mapshape": SNAPSHOT / "gis" / "mapshape",
        asset_root / "AI-For-Energy-parser" / "tessdata": SNAPSHOT / "ocr" / "tessdata",
        asset_root / "data" / "derived_gis": SNAPSHOT / "runtime" / "data" / "derived_gis",
        asset_root / "backend" / "data" / "processed" / "eo": (
            SNAPSHOT / "runtime" / "backend" / "data" / "processed" / "eo"
        ),
        asset_root / "AI-For-Energy-parser" / "storage" / "canonical": (
            SNAPSHOT / "runtime" / "AI-For-Energy-parser" / "storage" / "canonical"
        ),
        asset_root / "AI-For-Energy-parser" / "storage" / "bronze" / "spatial_representations": (
            SNAPSHOT / "runtime" / "AI-For-Energy-parser" / "storage" / "bronze" / "spatial_representations"
        ),
        asset_root / "AI-For-Energy-parser" / "storage" / "bronze" / "manifests": (
            SNAPSHOT / "runtime" / "AI-For-Energy-parser" / "storage" / "bronze" / "manifests"
        ),
        asset_root / "AI-For-Energy-parser" / "storage" / "bronze" / "derived" / "hydro_wave1": (
            SNAPSHOT / "runtime" / "AI-For-Energy-parser" / "storage" / "bronze" / "derived" / "hydro_wave1"
        ),
        asset_root / "AI-For-Energy-parser" / "storage" / "bronze" / "derived" / "hydro_kazakhstan": (
            SNAPSHOT / "runtime" / "AI-For-Energy-parser" / "storage" / "bronze" / "derived" / "hydro_kazakhstan"
        ),
        asset_root / "AI-For-Energy-parser" / "storage" / "forecast": (
            SNAPSHOT / "runtime" / "AI-For-Energy-parser" / "storage" / "forecast"
        ),
    }
    for source, target in runtime_sources.items():
        if not source.is_dir():
            raise SystemExit(f"Required runtime asset directory is missing: {source}")
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(source, target)

    qgis_project_source = asset_root / "qgis" / "projects" / "energy_kz.qgz"
    if not qgis_project_source.is_file():
        raise SystemExit(f"Required QGIS project is missing: {qgis_project_source}")
    qgis_project_target = SNAPSHOT / "gis" / "energy_kz.qgz"
    qgis_project_target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(qgis_project_source, qgis_project_target)

    national_publication = (
        asset_root / "AI-For-Energy-parser" / "storage" / "publications"
        / "kazakhstan_water" / "basin_boundaries.geojson"
    )
    if not national_publication.is_file():
        raise SystemExit(f"Eight-basin publication is missing: {national_publication}")
    shutil.copy2(national_publication, SNAPSHOT / "gis" / "basin_boundaries.geojson")
    admin_publication = national_publication.with_name("administrative_boundaries.geojson")
    if admin_publication.is_file():
        shutil.copy2(admin_publication, SNAPSHOT / "gis" / admin_publication.name)

    graphdb_license_source = asset_root / "AI-For-Energy-parser" / "secrets" / "graphdb.license"
    if graphdb_license_source.is_file():
        graphdb_license_target = SNAPSHOT / "licenses" / "graphdb.license"
        graphdb_license_target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(graphdb_license_source, graphdb_license_target)

    source_bundle = (
        args.source_bundle.resolve()
        if args.source_bundle
        else asset_root / "transfer" / "AI-For-Energy-source.zip"
    )
    if source_bundle.is_file():
        shutil.copy2(source_bundle, OUT / source_bundle.name)

    snapshot["bundle_revision"] = "v3-national-container"
    snapshot["bundle_finalized_at"] = datetime.now(timezone.utc).isoformat()
    snapshot["runtime_assets"] = {
        "qgis_generated_layers": len(list((SNAPSHOT / "gis" / "qgis-data").glob("*.geojson"))),
        "qgis_project": "gis/energy_kz.qgz",
        "basin_shapefile_bundle": "gis/mapshape",
        "ocr_engine": "tesseract",
        "ocr_languages": ["kaz", "rus", "eng"],
        "ubuntu_installer": "install_ubuntu.sh",
        "windows_installer": "install_windows.ps1",
        "source_bundle": (
            "AI-For-Energy-source.zip" if source_bundle.is_file() else None
        ),
        "graphdb_license_in_private_bundle": graphdb_license_source.is_file(),
        "runtime_data_tree": "runtime/",
        "national_basin_boundaries": "gis/basin_boundaries.geojson",
        "national_reference_hydrography": (
            "runtime/AI-For-Energy-parser/storage/bronze/derived/hydro_kazakhstan"
        ),
        "national_hydropower_publication": (
            "application image: backend/resources/kazakhstan-national-hydropower.geojson"
        ),
        "forecast_seed": (
            "runtime/AI-For-Energy-parser/storage/forecast"
        ),
        "container_launchers": ["up.ps1", "up.sh"],
    }
    snapshot["files"] = {
        relative: metadata
        for relative, metadata in snapshot["files"].items()
        if "/" not in relative
    }
    for path in sorted(SNAPSHOT.rglob("*")):
        if path.is_file() and path != SNAPSHOT_MANIFEST:
            relative = path.relative_to(SNAPSHOT).as_posix()
            snapshot["files"][relative] = {
                "sha256": sha(path), "bytes": path.stat().st_size
            }
    snapshot["runtime_asset_verification"] = "VERIFIED"
    SNAPSHOT_MANIFEST.write_text(
        json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    card_path = OUT / "README.md"
    card = card_path.read_text(encoding="utf-8")
    deployment = f"""

## Deployment snapshot

`deployment_snapshot/` is a private, restore-verified hand-off of the current application data layer. Its immutable manifest records {snapshot['dwh']['table_rows_sum']:,} rows across {snapshot['dwh']['tables']} physical DWH tables (plus {snapshot['dwh']['views']} views) and {snapshot['graphdb']['total_triples']:,} GraphDB triples across {len(snapshot['graphdb']['named_graph_counts'])} named graphs. It also carries the generated GIS/QGIS layers, basin shapefile bundle, EO catalog/artifacts, canonical and spatial runtime registries, exact-basin HydroSHEDS subsets, QGIS project, Tesseract `kaz`/`rus`/`eng` language data and Windows/Ubuntu restore launchers. It excludes the application user/authentication database and access tokens.

The private repository also carries `AI-For-Energy-source.zip`, generated from the matching immutable Git commit. Place the extracted dataset directory beside that source bundle and any optional offline Docker image bundles. The one-command installers discover `ai-energy-deployment-snapshot.json`, check SHA-256 hashes, create the GraphDB repository when needed, restore both stores, install the OCR runtime, publish QGIS assets and verify counts before starting the application.
"""
    if "## Deployment snapshot" in card:
        card = card.split("## Deployment snapshot", 1)[0].rstrip()
    card_path.write_text(card + deployment + "\n", encoding="utf-8")

    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    manifest["deployment_snapshot"] = {
        "path": "deployment_snapshot/ai-energy-deployment-snapshot.json",
        "restore_verification": "VERIFIED",
        "dwh_table_rows_sum": snapshot["dwh"]["table_rows_sum"],
        "dwh_tables": snapshot["dwh"]["tables"],
        "dwh_views": snapshot["dwh"]["views"],
        "graphdb_total_triples": snapshot["graphdb"]["total_triples"],
        "graphdb_named_graphs": len(snapshot["graphdb"]["named_graph_counts"]),
        "bundle_revision": snapshot["bundle_revision"],
        "runtime_asset_verification": snapshot["runtime_asset_verification"],
        "qgis_generated_layers": snapshot["runtime_assets"]["qgis_generated_layers"],
        "ocr_languages": snapshot["runtime_assets"]["ocr_languages"],
        "national_basin_coverage": "ALL_EIGHT_KAZAKHSTAN_WATER_BASINS",
    }
    manifest["portable_container"] = {
        "source_revision": subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True,
            capture_output=True, check=True,
        ).stdout.strip(),
        "application_image": "ai-su-app:local",
        "profiles": ["core", "full"],
        "dataset_repository": str(manifest.get("target") or ""),
        "model_repository": "TimurIshmurzinDS/AI-Su-model-8b",
        "private_env_in_dataset": False,
    }
    manifest["files"] = {}
    for path in sorted(OUT.rglob("*")):
        if path.is_file() and path != MANIFEST:
            relative = path.relative_to(OUT).as_posix()
            manifest["files"][relative] = {
                "sha256": sha(path), "bytes": path.stat().st_size
            }
    MANIFEST.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(manifest["deployment_snapshot"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
