"""Recompute connected-target masks from an immutable open-water ZIP archive."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
import zipfile
from pathlib import Path

import numpy as np
from rasterio.io import MemoryFile

from backend.eo.full_extent import associate_target_water, pixel_weights


JOB_ID = re.compile(r"open-s2-[A-Za-z0-9_-]{1,80}\Z")
MONTH = re.compile(r"20\d{2}-(0[1-9]|1[0-2])\Z")
EXPECTED_SCOPE = "BALKHASH_LAKE"
EXPECTED_COMPONENT = "balkhash-search-envelope-5km-v1"
EXPECTED_SEED_COMPONENT = "balkhash-physical-reference-v1"
EXPECTED_ASSOCIATION = "CONNECTED_TO_REFERENCE_SEED"
EXPECTED_ARCHIVE_JOBS = {
    "open-s2-3546762d55b25002b7862833": {
        "scope": "ILI_DELTA",
        "component_id": "ili-delta-ramsar-west-analytical-envelope-v1",
        "geometry_sha256": "5853abdb0a47065890172e1b2d1c4045414d202096ca8436965bad440970004b",
        "association": "ALL_CLASSIFIED_WATER_WITHIN_AOI",
    },
    "open-s2-bc7710b5ea5d12b79dac147e": {
        "scope": "ILI_KAZAKHSTAN_RIVER",
        "component_id": "ili-kazakhstan-search-corridor-1.5km-v1",
        "geometry_sha256": "e7a109e429563059d67eb522db53ca67ac0e4e178b7b37189aaba50179bca53a",
        "association": "ALL_CLASSIFIED_WATER_WITHIN_AOI",
    },
    "open-s2-f5d307974aa9fc6a8d84dbc0": {
        "scope": EXPECTED_SCOPE,
        "component_id": EXPECTED_COMPONENT,
        "geometry_sha256": "f74eb27541781295c0f75d0643d80c4c020870acb0c43ddbde8706536d4c2a5b",
        "association": EXPECTED_ASSOCIATION,
        "seed_component_id": EXPECTED_SEED_COMPONENT,
        "seed_sha256": "9cd852ac7ac7907980f78da8667674069b88918a6b69dfdeca880a4389073a33",
    },
}


def _encoded(document: dict) -> bytes:
    return json.dumps(document, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _verified_json(archive: zipfile.ZipFile, name: str) -> tuple[dict, bytes]:
    raw = archive.read(name)
    document = json.loads(raw)
    checksum = document.pop("_sha256", None)
    if checksum != hashlib.sha256(_encoded(document)).hexdigest():
        raise ValueError("ARCHIVE_ASSOCIATION_METADATA_CHECKSUM_MISMATCH")
    return document, raw


def _zip_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _close(left: float, right: float) -> bool:
    return math.isclose(float(left), float(right), rel_tol=1e-9, abs_tol=1e-6)


def _associate_all_classified_water(tile_results: list[dict]) -> dict:
    """Replay the explicitly unseeded all-classified-water AOI association."""
    if not tile_results:
        raise ValueError("TARGET_ASSOCIATION_TILES_REQUIRED")
    masks = {}
    area_m2 = 0.0
    pixels = 0
    for item in tile_results:
        tile = item["tile"]
        classification = np.asarray(item["classification"])
        expected = (int(tile["height"]), int(tile["width"]))
        if classification.shape != expected:
            raise ValueError("TARGET_ASSOCIATION_CLASSIFICATION_SHAPE_MISMATCH")
        water = classification == 2
        masks[str(tile["tile_id"])] = water
        area_m2 += float(pixel_weights(tile)[water].sum() * float(tile["pixel_area_m2"]))
        pixels += int(water.sum())
    return {
        "state": "COMPLETE" if pixels else "NO_TARGET_WATER",
        "association_method": "ALL_CLASSIFIED_WATER_WITHIN_AOI",
        "target_water_area_km2": area_m2 / 1_000_000,
        "candidate_water_area_km2": area_m2 / 1_000_000,
        "excluded_disconnected_water_area_km2": 0.0,
        "selected_pixel_count": pixels,
        "candidate_water_pixel_count": pixels,
        "masks": masks,
    }


def audit_archive_month(archive_path: Path, job_id: str, month: str) -> dict:
    """Replay one allowlisted archive month and require exact target-mask agreement."""
    if not JOB_ID.fullmatch(job_id) or not MONTH.fullmatch(month):
        raise ValueError("ARCHIVE_ASSOCIATION_ARGUMENT_INVALID")
    path = Path(archive_path)
    if not path.is_file():
        raise ValueError("ARCHIVE_ASSOCIATION_ARCHIVE_NOT_FOUND")
    root = f"AI-SU_OPEN_WATER/archive/{job_id}/"
    with zipfile.ZipFile(path) as zf:
        names = set(zf.namelist())
        plan_path = root + "plan.json"
        plan, plan_bytes = _verified_json(zf, plan_path)
        provenance = plan.get("provenance") or {}
        seed_record = plan.get("reference_seed") or {}
        seed = seed_record.get("geometry")
        if provenance.get("geometry_sha256") != (plan.get("grid") or {}).get("geometry_sha256"):
            raise ValueError("ARCHIVE_ASSOCIATION_GEOMETRY_CHECKSUM_MISMATCH")
        expected_profile = EXPECTED_ARCHIVE_JOBS.get(job_id)
        if expected_profile:
            profile_matches = all((
                provenance.get("scope") == expected_profile["scope"],
                provenance.get("component_id") == expected_profile["component_id"],
                provenance.get("geometry_sha256") == expected_profile["geometry_sha256"],
                plan.get("target_association") == expected_profile["association"],
            ))
        else:
            # Keep synthetic/other callers restricted to the original tested
            # Balkhash contract; real non-Balkhash jobs must be hash-pinned above.
            profile_matches = all((
                provenance.get("scope") == EXPECTED_SCOPE,
                provenance.get("component_id") == EXPECTED_COMPONENT,
                plan.get("target_association") == EXPECTED_ASSOCIATION,
                seed_record.get("component_id") == EXPECTED_SEED_COMPONENT,
            ))
        if not profile_matches:
            raise ValueError("ARCHIVE_ASSOCIATION_SCOPE_MISMATCH")
        if plan.get("target_association") == EXPECTED_ASSOCIATION:
            if (not isinstance(seed, dict)
                    or hashlib.sha256(_encoded(seed)).hexdigest() != seed_record.get("geometry_sha256")
                    or (expected_profile and (
                        seed_record.get("component_id") != expected_profile.get("seed_component_id")
                        or seed_record.get("geometry_sha256") != expected_profile.get("seed_sha256")
                    ))):
                raise ValueError("ARCHIVE_ASSOCIATION_SEED_CHECKSUM_MISMATCH")
        elif plan.get("target_association") != "ALL_CLASSIFIED_WATER_WITHIN_AOI":
            raise ValueError("ARCHIVE_ASSOCIATION_METHOD_UNSUPPORTED")
        if month not in plan.get("months", []):
            raise ValueError("ARCHIVE_ASSOCIATION_MONTH_NOT_PLANNED")

        month_root = root + f"months/{month}/"
        result, _ = _verified_json(zf, month_root + "result.json")
        result_summary = result.get("summary") or {}
        if (result.get("schema") != "open-archive-month-result/v1"
                or result.get("job_id") != job_id or result.get("month") != month
                or result.get("plan_sha256") != hashlib.sha256(plan_bytes).hexdigest()
                or result_summary.get("month") != month
                or result_summary.get("target_association") != plan.get("target_association")):
            raise ValueError("ARCHIVE_ASSOCIATION_RESULT_METADATA_INVALID")

        tiles = plan["grid"].get("tiles") or []
        tile_ids = [tile.get("tile_id") for tile in tiles]
        if not tile_ids or len(tile_ids) != len(set(tile_ids)):
            raise ValueError("ARCHIVE_ASSOCIATION_TILE_PLAN_INVALID")
        entries = result_summary.get("target_mask_tiles") or []
        entry_by_tile = {entry.get("tile_id"): entry for entry in entries}
        if len(entries) != len(tile_ids) or set(entry_by_tile) != set(tile_ids):
            raise ValueError("ARCHIVE_ASSOCIATION_MASK_SET_INCOMPLETE")

        inputs, candidate_area, unknown_area = [], 0.0, 0.0
        replay_files = {}
        for tile in tiles:
            tile_id = tile["tile_id"]
            stem = month_root + tile_id
            metadata, _ = _verified_json(zf, stem + ".json")
            raster_bytes = zf.read(stem + ".tif")
            if hashlib.sha256(raster_bytes).hexdigest() != metadata.get("raster_sha256"):
                raise ValueError("ARCHIVE_ASSOCIATION_CLASSIFICATION_CHECKSUM_MISMATCH")
            with MemoryFile(raster_bytes) as memory:
                with memory.open() as raster:
                    expected_transform = tuple(float(v) for v in tile["transform"])
                    if (raster.width != tile["width"] or raster.height != tile["height"]
                            or str(raster.crs) != str(tile["crs"])
                            or not np.allclose(tuple(raster.transform)[:6], expected_transform, rtol=0, atol=1e-8)):
                        raise ValueError("ARCHIVE_ASSOCIATION_CLASSIFICATION_GRID_MISMATCH")
                    classification = raster.read(1)
            if classification.shape != (tile["height"], tile["width"]):
                raise ValueError("ARCHIVE_ASSOCIATION_CLASSIFICATION_SHAPE_MISMATCH")
            inputs.append({"tile": tile, "classification": classification})
            tile_summary = metadata.get("summary") or {}
            candidate_area += float(tile_summary.get("water_area_km2") or 0.0)
            unknown_area += float(tile_summary.get("unknown_area_km2") or 0.0)

            entry = entry_by_tile[tile_id]
            target_path = f"months/{month}/{tile_id}.target.tif"
            if entry.get("relative_path") != target_path:
                raise ValueError("ARCHIVE_ASSOCIATION_MASK_PATH_INVALID")
            target_bytes = zf.read(month_root + tile_id + ".target.tif")
            if hashlib.sha256(target_bytes).hexdigest() != entry.get("sha256"):
                raise ValueError("ARCHIVE_ASSOCIATION_SAVED_MASK_CHECKSUM_MISMATCH")
            replay_files[tile_id] = (target_bytes, classification)

        if plan["target_association"] == EXPECTED_ASSOCIATION:
            replay = associate_target_water(inputs, seed)
        else:
            replay = _associate_all_classified_water(inputs)
        saved_masks_match = True
        for tile in tiles:
            tile_id = tile["tile_id"]
            target_bytes, classification = replay_files[tile_id]
            expected_values = np.where(classification == 255, 255,
                                       replay["masks"][tile_id].astype("uint8"))
            with MemoryFile(target_bytes) as memory:
                with memory.open() as raster:
                    if (raster.width != tile["width"] or raster.height != tile["height"]
                            or str(raster.crs) != str(tile["crs"])
                            or not np.allclose(tuple(raster.transform)[:6], tile["transform"], rtol=0, atol=1e-8)
                            or not np.array_equal(raster.read(1), expected_values)):
                        saved_masks_match = False
                        break
        checks = {
            "target_water_area_km2": _close(result_summary.get("water_area_km2"), replay["target_water_area_km2"]),
            "candidate_water_area_km2": _close(result_summary.get("candidate_water_area_km2"), candidate_area),
            "excluded_disconnected_water_area_km2": _close(
                result_summary.get("excluded_disconnected_water_area_km2"),
                replay["excluded_disconnected_water_area_km2"],
            ),
            "selected_pixel_count": result_summary.get("association_selected_pixels") == replay["selected_pixel_count"],
            "candidate_pixel_count": result_summary.get("association_candidate_pixels") == replay["candidate_water_pixel_count"],
            "association_method": result_summary.get("association_method") == replay["association_method"],
            "saved_target_masks": saved_masks_match,
        }
        if not all(checks.values()):
            raise ValueError("ARCHIVE_ASSOCIATION_REPLAY_MISMATCH:" + ",".join(k for k, v in checks.items() if not v))
        return {
            "schema": "open-water-association-replay/v1",
            "status": "PASS",
            "archive_sha256": _zip_sha256(path),
            "job_id": job_id,
            "plan_sha256": hashlib.sha256(plan_bytes).hexdigest(),
            "scope": provenance["scope"],
            "component_id": provenance["component_id"],
            "geometry_sha256": provenance.get("geometry_sha256"),
            "reference_seed_component_id": seed_record.get("component_id"),
            "reference_seed_sha256": seed_record.get("geometry_sha256"),
            "month": month,
            "tile_count": len(tiles),
            "target_association": plan["target_association"],
            "association_method": replay["association_method"],
            "target_water_area_km2": replay["target_water_area_km2"],
            "candidate_water_area_km2": candidate_area,
            "excluded_disconnected_water_area_km2": replay["excluded_disconnected_water_area_km2"],
            "unknown_area_km2": unknown_area,
            "valid_pixel_fraction": result_summary.get("valid_pixel_fraction"),
            "quality_state": result_summary.get("state"),
            "selected_pixel_count": replay["selected_pixel_count"],
            "candidate_pixel_count": replay["candidate_water_pixel_count"],
            "saved_target_masks_match_replay": saved_masks_match,
            "checks": checks,
            "scientific_validation": result_summary.get("scientific_validation", "COMPUTED_UNVALIDATED"),
            "limitations": [
                "This independently replays target association from the archived classification rasters; it does not validate the water classification against ground truth.",
            *(["The physical reference polygon is a versioned OpenStreetMap snapshot, not an official shoreline or a date-specific water boundary."]
              if plan["target_association"] == EXPECTED_ASSOCIATION else
              ["ALL_CLASSIFIED_WATER_WITHIN_AOI counts every classified water pixel inside the pinned analytical AOI; it does not identify a named waterbody or validate river-bank geometry."]),
                "Interpret the reported area with the archive quality state and unknown-area bound; incomplete coverage is not zero water.",
            ],
        }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--job-id", required=True)
    parser.add_argument("--month", required=True)
    args = parser.parse_args(argv)
    try:
        result = audit_archive_month(args.archive, args.job_id, args.month)
    except (OSError, ValueError, KeyError, zipfile.BadZipFile, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "FAIL", "error": str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
