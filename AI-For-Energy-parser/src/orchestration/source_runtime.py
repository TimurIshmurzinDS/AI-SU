"""Small source-specific operations used by the unified production runner."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import date, datetime, timezone
from pathlib import Path

from src.storage.catalog import AssetCatalog


PARSER_ROOT = Path(__file__).resolve().parents[2]
PROJECT_ROOT = PARSER_ROOT.parent
SOURCE_CLOSURE_ROOT = PARSER_ROOT / "storage" / "orchestration" / "source_closure"


def _profile(asset) -> str:
    return str(
        (asset.metadata.get("discovery_metadata") or {}).get("source_profile") or ""
    ).casefold()


def public_fact_load() -> dict:
    from src.sources.connectors.public_hydro_facts import (
        load_korem_awards_to_dwh,
        load_samruk_moynak_to_dwh,
    )

    assets = list(AssetCatalog().iter_assets())
    outputs = {}
    for profile, loader in (
        ("samruk-energy-hydro", load_samruk_moynak_to_dwh),
        ("korem-hydro-auctions", load_korem_awards_to_dwh),
    ):
        matches = [asset for asset in assets if _profile(asset) == profile]
        if not matches:
            raise RuntimeError(f"NO_SOURCE_ASSET:{profile}")
        latest = max(matches, key=lambda item: item.retrieved_at)
        outputs[profile] = loader(latest.asset_id)
    return outputs


def kegoc_generation_load() -> dict:
    """Load official annual plant-level generation for basin HPPs."""
    from src.sources.connectors.kegoc_hpp_generation import load

    return load()


def finalize_kazhydromet(start: date, end: date) -> dict:
    from src.cli_canonical import build_asset as build_canonical
    from src.cli_dwh import load as load_dwh
    from src.cli_facts import build_asset as build_candidates
    from src.cli_validation import validate_asset
    from src.domain.kazhydromet.product import is_kazhydromet_hydrology_asset
    from src.dwh.db import connect

    selected = [
        asset
        for asset in AssetCatalog().find_by_source("kazhydromet")
        if asset.publication_date
        and start <= asset.publication_date <= end
        and asset.metadata.get("evidence_path")
        and is_kazhydromet_hydrology_asset(asset)
    ]
    with connect() as connection, connection.cursor() as cursor:
        cursor.execute("SELECT asset_id FROM dim_document")
        loaded_documents = {str(row[0]) for row in cursor.fetchall()}

    processed: list[str] = []
    reused: list[str] = []
    failures: list[dict[str, str]] = []
    for asset in selected:
        asset_id = asset.asset_id
        manifest_paths = [PARSER_ROOT / path / asset_id / "manifest.json" for path in (
            "storage/candidates", "storage/validated", "storage/canonical/assets",
        )]
        canonical_total: int | None = None
        if manifest_paths[-1].is_file():
            try:
                canonical_total = int(json.loads(
                    manifest_paths[-1].read_text(encoding="utf-8")
                ).get("total") or 0)
            except (OSError, ValueError, TypeError):
                canonical_total = None
        complete = all(path.is_file() for path in manifest_paths) and (
            canonical_total == 0 or asset_id in loaded_documents
        )
        if complete:
            reused.append(asset_id)
            continue
        try:
            if not manifest_paths[0].is_file():
                build_candidates(asset_id)
            if not manifest_paths[1].is_file():
                validate_asset(asset_id)
            if not manifest_paths[2].is_file():
                build_canonical(asset_id)
            load_dwh(asset=asset_id)
            processed.append(asset_id)
        except Exception as exc:
            failures.append({
                "asset_id": asset_id,
                "error_type": type(exc).__name__,
                "error": str(exc),
            })
    result = {
        "selected_assets": len(selected),
        "processed_assets": len(processed),
        "reused_assets": len(reused),
        "failed_assets": len(failures),
        "processed_asset_ids": processed,
        "failures": failures,
    }
    SOURCE_CLOSURE_ROOT.mkdir(parents=True, exist_ok=True)
    runtime_report = {
        "source": "Kazhydromet",
        "window_start": start.isoformat(),
        "window_end": end.isoformat(),
        "selected_asset_count": len(selected),
        "completed_asset_count": len(processed) + len(reused),
        "processed_asset_count": len(processed),
        "reused_asset_count": len(reused),
        "errors": failures,
        "finished_at": datetime.now(timezone.utc).isoformat(),
    }
    (SOURCE_CLOSURE_ROOT / "kazhydromet_runtime.json").write_text(
        json.dumps(runtime_report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return result


def osm_replay() -> dict:
    assets = AssetCatalog().find_by_source("OpenStreetMap Ile-Balkhash EO geometries")
    if not assets:
        raise RuntimeError("NO_OSM_RAW_SNAPSHOT")
    latest = max(assets, key=lambda item: item.retrieved_at)
    command = [
        sys.executable,
        str(PROJECT_ROOT / "scripts" / "import_osm_eo_geometries.py"),
        "--apply",
        "--asset-id",
        latest.asset_id,
    ]
    child_env = os.environ.copy()
    child_env["PYTHONIOENCODING"] = "utf-8"
    completed = subprocess.run(
        command, cwd=PROJECT_ROOT, check=False, env=child_env,
    )
    if completed.returncode:
        raise RuntimeError(f"OSM_REPLAY_EXIT_{completed.returncode}")
    return {"asset_id": latest.asset_id, "status": "REPLAYED"}


def reference_check() -> dict:
    from src.hydrography.hydrosheds_ingest import extract_basin_subset
    from src.hydrography.hydrolakes import resolve_named_basin_features

    manifests = PARSER_ROOT / "storage" / "bronze" / "derived" / "hydro_wave1"
    coarse_counts: dict[str, int] = {}
    basin_counts: dict[str, int] = {}
    coarse_paths = sorted(manifests.glob("*_bbox_subset.geojson"))
    for coarse_path in coarse_paths:
        extract_basin_subset(coarse_path)
    for path in manifests.glob("*_bbox_subset.json"):
        payload = json.loads(path.read_text(encoding="utf-8"))
        coarse_counts[str(payload.get("source_name"))] = (
            coarse_counts.get(str(payload.get("source_name")), 0)
            + int(payload.get("feature_count") or 0)
        )
    for path in manifests.glob("*_basin_subset.json"):
        payload = json.loads(path.read_text(encoding="utf-8"))
        basin_counts[str(payload.get("source_name"))] = (
            basin_counts.get(str(payload.get("source_name")), 0)
            + int(payload.get("feature_count") or 0)
        )
    required = {"HydroRIVERS", "HydroBASINS", "HydroLAKES"}
    missing = sorted(required - set(basin_counts))
    if missing:
        raise RuntimeError("MISSING_REFERENCE_SUBSET:" + ",".join(missing))
    hydrolakes_resolution = resolve_named_basin_features()
    return {
        "status": "READY",
        "scope": "ILE_BALKHASH_POLYGON_INTERSECTION",
        "coarse_feature_counts": coarse_counts,
        "basin_feature_counts": basin_counts,
        "hydrolakes_resolution": hydrolakes_resolution,
    }


def eo_check() -> dict:
    assets = AssetCatalog().find_by_source("Copernicus Data Space EO derived")
    if not assets:
        raise RuntimeError("NO_PERSISTED_EO_DERIVED_ASSET")
    latest = max(assets, key=lambda item: item.retrieved_at)
    return {
        "status": "READY",
        "provider": "Copernicus Data Space",
        "asset_id": latest.asset_id,
        "retrieved_at": latest.retrieved_at.isoformat(),
    }


def main() -> int:
    # Child processes are commonly launched from a Windows cp1251 console.
    # Source names legitimately contain Kazakh characters, so keep successful
    # ingestion from being reported as failed merely while printing JSON.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")

    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action",
        choices=(
            "public-facts", "kegoc-generation", "finalize-kazhydromet", "osm-replay",
            "reference-check", "eo-check",
        ),
    )
    parser.add_argument("--from-date")
    parser.add_argument("--to-date")
    args = parser.parse_args()
    if args.action == "public-facts":
        result = public_fact_load()
    elif args.action == "kegoc-generation":
        result = kegoc_generation_load()
    elif args.action == "finalize-kazhydromet":
        if not args.from_date or not args.to_date:
            parser.error("finalize-kazhydromet requires --from-date and --to-date")
        result = finalize_kazhydromet(
            date.fromisoformat(args.from_date), date.fromisoformat(args.to_date)
        )
    elif args.action == "osm-replay":
        result = osm_replay()
    elif args.action == "eo-check":
        result = eo_check()
    else:
        result = reference_check()
    print(json.dumps(result, ensure_ascii=False, default=str, indent=2))
    return 1 if args.action == "finalize-kazhydromet" and result.get("failed_assets") else 0


if __name__ == "__main__":
    raise SystemExit(main())
