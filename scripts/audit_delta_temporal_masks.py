"""Read-only same-grid comparison of three archived monthly water masks."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import sys
import zipfile

import numpy as np
import rasterio
from rasterio.io import MemoryFile


METHOD = "open-s2-ndwi-fixed-grid-v2-radiometry"


def _read_json(archive: zipfile.ZipFile, member: str) -> dict:
    try:
        value = json.loads(archive.read(member))
    except (KeyError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ValueError(f"ARCHIVE_JSON_MISSING_OR_INVALID:{member}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"ARCHIVE_JSON_SCHEMA_INVALID:{member}")
    return value


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _job_root(archive: zipfile.ZipFile, job_id: str, first_month: str) -> str:
    suffix = f"/{job_id}/months/{first_month}/result.json"
    matches = [name for name in archive.namelist() if name.endswith(suffix)]
    if len(matches) != 1:
        raise ValueError("ARCHIVE_JOB_OR_MONTH_NOT_UNIQUE")
    return matches[0][:-len(suffix)] + f"/{job_id}"


def _validated_months(months) -> tuple[str, str, str]:
    if not isinstance(months, (list, tuple)) or len(months) != 3:
        raise ValueError("THREE_MONTHS_REQUIRED")
    normalized = tuple(str(value) for value in months)
    if len(set(normalized)) != 3:
        raise ValueError("THREE_DISTINCT_MONTHS_REQUIRED")
    try:
        years = [int(value[:4]) for value in normalized]
        month_numbers = [int(value[5:7]) for value in normalized]
        if any(len(value) != 7 or value[4] != "-" for value in normalized):
            raise ValueError
        if any(not 1 <= month <= 12 for month in month_numbers):
            raise ValueError
    except (ValueError, IndexError) as exc:
        raise ValueError("MONTH_FORMAT_INVALID") from exc
    if month_numbers[0] != month_numbers[1] or month_numbers[1] != month_numbers[2]:
        raise ValueError("SAME_CALENDAR_MONTH_REQUIRED")
    if years != sorted(years) or len(set(years)) != 3:
        raise ValueError("THREE_INCREASING_YEARS_REQUIRED")
    return normalized


def audit_temporal_mask_change(archive_path: Path, job_id: str,
                               months=("2024-03", "2025-03", "2026-03")) -> dict:
    """Compare water-class persistence/change without inferring physical accuracy.

    The archive is opened read-only. It must contain one complete monthly result
    per requested year, a single pinned job plan/AOI, and byte-aligned mask tiles.
    """
    archive_path = Path(archive_path)
    months = _validated_months(months)
    if not isinstance(job_id, str) or not job_id or "/" in job_id or "\\" in job_id:
        raise ValueError("JOB_ID_INVALID")
    archive_sha = _sha256_file(archive_path)
    totals = {month: {"water_pixels": 0, "unknown_pixels": 0, "inside_pixels": 0,
                      "valid_pixel_fraction": None, "water_pixels_by_source": {},
                      "selected_pixels_by_source": {}, "water_pixels_by_date": {},
                      "selected_pixels_by_date": {}}
              for month in months}
    month_rows = {}
    tile_arrays = {month: {} for month in months}
    tile_bounds = {month: {} for month in months}
    tile_positive_change = {}
    grid_signatures = {}

    try:
        with zipfile.ZipFile(archive_path, "r") as archive:
            job_root = _job_root(archive, job_id, months[0])
            plan_path = f"{job_root}/plan.json"
            plan_bytes = archive.read(plan_path)
            plan = json.loads(plan_bytes)
            provenance = plan.get("provenance") or {}
            geometry_sha = provenance.get("geometry_sha256")
            if not isinstance(geometry_sha, str) or len(geometry_sha) != 64:
                raise ValueError("PLAN_GEOMETRY_CHECKSUM_MISSING")
            if (plan.get("grid", {}).get("method_version") != METHOD
                    and plan.get("method_version") != METHOD):
                raise ValueError("PLAN_METHOD_UNEXPECTED")
            plan_sha = hashlib.sha256(plan_bytes).hexdigest()

            tile_ids_by_month = {}
            for month in months:
                month_root = f"{job_root}/months/{month}/"
                result_path = month_root + "result.json"
                result = _read_json(archive, result_path)
                summary = result.get("summary") or {}
                if result.get("job_id") != job_id or result.get("month") != month:
                    raise ValueError(f"MONTH_RESULT_IDENTITY_MISMATCH:{month}")
                if result.get("plan_sha256") != plan_sha:
                    raise ValueError(f"MONTH_PLAN_HASH_MISMATCH:{month}")
                if (summary.get("month") != month or summary.get("state") != "COMPLETE"
                        or summary.get("method_version") != METHOD
                        or summary.get("missing_tiles") != 0):
                    raise ValueError(f"MONTH_NOT_COMPLETE_OR_METHOD_MISMATCH:{month}")
                month_rows[month] = summary
                totals[month]["valid_pixel_fraction"] = summary.get("valid_pixel_fraction")

                raster_members = [
                    name for name in archive.namelist()
                    if name.startswith(month_root + "tile-")
                    and name.endswith(".tif") and not name.endswith(".target.tif")
                ]
                ids = [PurePosixPath(name).name[:-4] for name in raster_members]
                if len(ids) != len(set(ids)) or not ids:
                    raise ValueError(f"MONTH_TILE_SET_INVALID:{month}")
                expected_tiles = summary.get("completed_tiles")
                planned_tiles = (plan.get("grid") or {}).get("tile_count")
                if expected_tiles != len(ids) or (planned_tiles is not None and expected_tiles != planned_tiles):
                    raise ValueError(f"MONTH_TILE_SET_INCOMPLETE:{month}")
                tile_ids_by_month[month] = set(ids)

                for name, tile_id in zip(raster_members, ids):
                    tile_meta = _read_json(archive, month_root + tile_id + ".json").get("summary") or {}
                    if tile_meta.get("tile_id") != tile_id or tile_meta.get("method_version") != METHOD:
                        raise ValueError(f"TILE_METADATA_MISMATCH:{month}:{tile_id}")
                    source_names = {}
                    source_dates = {}
                    observed_days = set(summary.get("observed_acquisition_days") or [])
                    for source in tile_meta.get("sources", []):
                        if not isinstance(source, dict) or "source_index" not in source or "scene_id" not in source:
                            raise ValueError(f"TILE_SOURCE_METADATA_INVALID:{month}:{tile_id}")
                        source_index_value = int(source["source_index"])
                        scene_id = str(source["scene_id"])
                        acquired = source.get("acquisition_datetime")
                        if not isinstance(acquired, str) or len(acquired) < 10:
                            raise ValueError(f"TILE_SOURCE_DATE_MISSING:{month}:{tile_id}")
                        acquired_day = acquired[:10]
                        if acquired_day not in observed_days:
                            raise ValueError(f"TILE_SOURCE_DATE_NOT_IN_MONTH_RESULT:{month}:{tile_id}")
                        if source_index_value in source_names or not scene_id:
                            raise ValueError(f"TILE_SOURCE_METADATA_INVALID:{month}:{tile_id}")
                        source_names[source_index_value] = scene_id
                        source_dates[source_index_value] = acquired_day
                        selected = source.get("selected_pixels")
                        if not isinstance(selected, int) or selected < 0:
                            raise ValueError(f"TILE_SOURCE_PIXEL_COUNT_INVALID:{month}:{tile_id}")
                        selected_counts = totals[month]["selected_pixels_by_source"]
                        selected_counts[scene_id] = selected_counts.get(scene_id, 0) + selected
                        date_counts = totals[month]["selected_pixels_by_date"]
                        date_counts[acquired_day] = date_counts.get(acquired_day, 0) + selected
                    try:
                        with MemoryFile(archive.read(name)) as memory_file:
                            with memory_file.open() as dataset:
                                if (dataset.count != 2
                                        or dataset.descriptions[0] is None
                                        or not dataset.descriptions[0].startswith("classification:")
                                        or dataset.descriptions[1] is None
                                        or not dataset.descriptions[1].startswith("source index")):
                                    raise ValueError(f"TILE_BANDS_INVALID:{month}:{tile_id}")
                                signature = (dataset.crs.to_string() if dataset.crs else None,
                                             dataset.width, dataset.height, tuple(dataset.transform))
                                classification = dataset.read(1)
                                source_index = dataset.read(2)
                                bounds = tuple(float(v) for v in dataset.bounds)
                    except (rasterio.errors.RasterioError, OSError) as exc:
                        raise ValueError(f"TILE_RASTER_INVALID:{month}:{tile_id}") from exc
                    if signature[0] != "EPSG:6933":
                        raise ValueError(f"TILE_CRS_UNEXPECTED:{month}:{tile_id}")
                    grid_signatures.setdefault(tile_id, {})[month] = signature
                    if not np.isin(classification, [0, 1, 2, 255]).all():
                        raise ValueError(f"TILE_CLASS_INVALID:{month}:{tile_id}")
                    inside = classification != 255
                    valid = np.isin(classification, [1, 2])
                    water = classification == 2
                    if np.any(valid & (source_index == 0)):
                        raise ValueError(f"TILE_SOURCE_INDEX_MISSING:{month}:{tile_id}")
                    for index in np.unique(source_index[water]):
                        if int(index) not in source_names:
                            raise ValueError(f"TILE_SOURCE_ID_MISSING:{month}:{tile_id}:{index}")
                    if int(water.sum()) != tile_meta.get("water_pixels"):
                        raise ValueError(f"TILE_WATER_COUNT_MISMATCH:{month}:{tile_id}")

                    totals[month]["water_pixels"] += int(water.sum())
                    totals[month]["unknown_pixels"] += int((inside & ~valid).sum())
                    totals[month]["inside_pixels"] += int(inside.sum())
                    for index, count in zip(*np.unique(source_index[water], return_counts=True)):
                        scene_id = source_names[int(index)]
                        source_counts = totals[month]["water_pixels_by_source"]
                        source_counts[scene_id] = source_counts.get(scene_id, 0) + int(count)
                        day = source_dates[int(index)]
                        water_dates = totals[month]["water_pixels_by_date"]
                        water_dates[day] = water_dates.get(day, 0) + int(count)
                    tile_arrays[month][tile_id] = (classification, bounds)
                    tile_bounds[month][tile_id] = bounds

                if totals[month]["water_pixels"] != summary.get("water_pixels"):
                    raise ValueError(f"MONTH_WATER_COUNT_MISMATCH:{month}")
                if totals[month]["inside_pixels"] != summary.get("inside_pixels"):
                    raise ValueError(f"MONTH_INSIDE_COUNT_MISMATCH:{month}")
                if totals[month]["unknown_pixels"] != summary.get("unknown_pixels"):
                    raise ValueError(f"MONTH_UNKNOWN_COUNT_MISMATCH:{month}")
                if summary.get("valid_pixels") is not None:
                    valid_count = summary["valid_pixels"]
                    if valid_count != totals[month]["inside_pixels"] - totals[month]["unknown_pixels"]:
                        raise ValueError(f"MONTH_VALID_COUNT_MISMATCH:{month}")
                    if sum(totals[month]["selected_pixels_by_source"].values()) != valid_count:
                        raise ValueError(f"MONTH_SOURCE_ASSIGNMENT_COUNT_MISMATCH:{month}")

            if not (tile_ids_by_month[months[0]] == tile_ids_by_month[months[1]]
                    == tile_ids_by_month[months[2]]):
                raise ValueError("TEMPORAL_MASK_TILE_SET_MISMATCH")
            for tile_id, month_signatures in grid_signatures.items():
                if any(month_signatures.get(month) != month_signatures.get(months[0]) for month in months[1:]):
                    raise ValueError(f"TEMPORAL_MASK_GRID_MISMATCH:{tile_id}")

            common_valid_pixels = 0
            water_in_all_three = 0
            water_2025_dry_2024_and_2026 = 0
            water_2025_unknown = 0
            for tile_id in sorted(tile_ids_by_month[months[0]]):
                a = tile_arrays[months[0]][tile_id][0]
                b = tile_arrays[months[1]][tile_id][0]
                c = tile_arrays[months[2]][tile_id][0]
                common_valid = np.isin(a, [1, 2]) & np.isin(b, [1, 2]) & np.isin(c, [1, 2])
                common_valid_pixels += int(common_valid.sum())
                water_a, water_b, water_c = a == 2, b == 2, c == 2
                water_in_all_three += int((common_valid & water_a & water_b & water_c).sum())
                changed = common_valid & water_b & (a == 1) & (c == 1)
                tile_positive_change[tile_id] = int(changed.sum())
                water_2025_dry_2024_and_2026 += int(changed.sum())
                water_2025_unknown += int((water_b & ((a == 0) | (c == 0))).sum())

    except (OSError, zipfile.BadZipFile, KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        if isinstance(exc, ValueError) and str(exc).startswith((
            "ARCHIVE_", "PLAN_", "MONTH_", "TILE_", "TEMPORAL_",
            "THREE_", "SAME_", "JOB_",
        )):
            raise
        raise ValueError("DELTA_MASK_AUDIT_FAILED") from exc

    top_tiles = sorted(tile_positive_change.items(), key=lambda item: (-item[1], item[0]))[:10]
    water_by_source = {}
    for month in months:
        water_by_source[month] = []
        for scene, count in sorted(totals[month]["water_pixels_by_source"].items(),
                                   key=lambda item: (-item[1], item[0]))[:10]:
            selected = totals[month]["selected_pixels_by_source"].get(scene, 0)
            water_by_source[month].append({
                "scene_id": scene,
                "water_pixels": count,
                "selected_pixels": selected,
                "water_share_percent": round(100 * count / selected, 6) if selected else None,
            })
        totals[month]["water_pixels_by_source"] = water_by_source[month]
        totals[month]["selected_pixel_count"] = sum(
            totals[month]["selected_pixels_by_source"].values()
        )
        del totals[month]["selected_pixels_by_source"]
        totals[month]["water_pixels_by_acquisition_date"] = [
            {"date": day,
             "water_pixels": totals[month]["water_pixels_by_date"].get(day, 0),
             "selected_pixels": count,
             "water_share_percent": round(100 * totals[month]["water_pixels_by_date"].get(day, 0) / count, 6)
             if count else None}
            for day, count in sorted(totals[month]["selected_pixels_by_date"].items())
        ]
        del totals[month]["water_pixels_by_date"]
        del totals[month]["selected_pixels_by_date"]
    return {
        "status": "PASS",
        "archive_sha256": archive_sha,
        "job_id": job_id,
        "geometry_sha256": geometry_sha,
        "method_version": METHOD,
        "comparison_months": list(months),
        "tile_count": len(tile_ids_by_month[months[0]]),
        "tile_sets_identical": True,
        "same_grid_per_tile": True,
        "water_pixels": {month: totals[month]["water_pixels"] for month in months},
        "monthly_masks": totals,
        "common_valid_pixels": common_valid_pixels,
        "water_in_all_three": water_in_all_three,
        "water_2025_dry_2024_and_2026": water_2025_dry_2024_and_2026,
        "water_2025_unknown_in_either_comparator": water_2025_unknown,
        "water_pixels_by_source": water_by_source,
        "water_pixels_by_acquisition_date": {
            month: totals[month]["water_pixels_by_acquisition_date"] for month in months
        },
        "top_tiles_2025_water_vs_dry_comparators": [
            {"tile_id": tile_id, "pixels": count,
             "bounds_epsg6933": list(tile_bounds[months[1]][tile_id])}
            for tile_id, count in top_tiles
        ],
        "scientific_interpretation": "SPATIAL_CHANGE_NOT_ACCURACY_OR_CAUSAL_EVIDENCE",
        "limitations": [
            "This compares archived classifications on a common grid; it does not reclassify raw Sentinel-2 reflectance.",
            "Water in one year and dry in both other years may be hydrological change or classification error.",
            "The same sensor family and algorithm are used; this is not independent ground truth.",
            "AOI is the documented analytical delta envelope, not an authoritative shoreline boundary.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--job-id", required=True)
    parser.add_argument("--months", nargs=3, default=("2024-03", "2025-03", "2026-03"))
    args = parser.parse_args()
    try:
        result = audit_temporal_mask_change(args.archive, args.job_id, args.months)
    except (OSError, ValueError, zipfile.BadZipFile) as exc:
        print(json.dumps({"status": "FAIL", "error": str(exc)}, ensure_ascii=False, indent=2))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
