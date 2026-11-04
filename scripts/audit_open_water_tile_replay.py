"""Recompute one archived tile from its pinned Sentinel-2 scenes, without writing rasters."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
import hashlib
import json
from pathlib import Path
import re
import sys
import zipfile

import numpy as np
from rasterio.io import MemoryFile

from backend.eo.full_extent import composite_tile
from scripts.audit_open_water_source_lineage import PREFIX, _scene_rank, _verified_json


JOB_ID = re.compile(r"open-s2-[A-Za-z0-9_-]{1,80}\Z")
MONTH = re.compile(r"20\d{2}-(0[1-9]|1[0-2])\Z")
TILE_ID = re.compile(r"tile-[A-Za-z0-9_-]{1,80}\Z")


def write_receipt(path: Path, receipt: dict) -> None:
    """Create a JSON evidence receipt without replacing an existing file."""
    path = Path(path)
    payload = json.dumps(receipt, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(payload)
        stream.flush()


def replay_archived_tile(archive_path: Path, job_id: str, month: str, tile_id: str,
                         *, reader=None, _archive=None, _archive_sha256=None) -> dict:
    """Recompose one archived tile and compare class/source-index bands exactly.

    The default reader uses only the pinned public COG URLs in the archived
    monthly catalogue. Tests and offline diagnostics may supply a pixel reader.
    No output files or archive mutations are made.
    """
    archive_path = Path(archive_path)
    if (not archive_path.is_file() or not JOB_ID.fullmatch(job_id)
            or not MONTH.fullmatch(month) or not TILE_ID.fullmatch(tile_id)):
        raise ValueError("ARCHIVE_TILE_REPLAY_ARGUMENT_INVALID")

    if _archive_sha256 is None:
        archive_digest = hashlib.sha256()
        with archive_path.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                archive_digest.update(block)
        archive_sha256 = archive_digest.hexdigest()
    else:
        archive_sha256 = _archive_sha256

    archive_context = zipfile.ZipFile(archive_path) if _archive is None else nullcontext(_archive)
    with archive_context as archive:
        root = f"{PREFIX}{job_id}"
        plan, plan_raw = _verified_json(archive, root + "/plan.json")
        if month not in plan.get("months", []):
            raise ValueError("ARCHIVE_TILE_REPLAY_MONTH_NOT_PLANNED")
        month_root = f"{root}/months/{month}/"
        result_doc, _ = _verified_json(archive, month_root + "result.json")
        if (result_doc.get("job_id") != job_id or result_doc.get("month") != month
                or result_doc.get("plan_sha256") != hashlib.sha256(plan_raw).hexdigest()):
            raise ValueError("ARCHIVE_TILE_REPLAY_MONTH_RESULT_INVALID")
        catalogue, catalogue_raw = _verified_json(archive, month_root + "catalogue.json")
        all_scenes = catalogue.get("scenes")
        if not isinstance(all_scenes, list):
            raise ValueError("ARCHIVE_TILE_REPLAY_CATALOGUE_INVALID")
        scene_by_id = {}
        for scene in all_scenes:
            scene_id = scene.get("scene_id") if isinstance(scene, dict) else None
            if not isinstance(scene_id, str) or not scene_id or scene_id in scene_by_id:
                raise ValueError("ARCHIVE_TILE_REPLAY_CATALOGUE_INVALID")
            scene_by_id[scene_id] = scene
        ranked_scenes = sorted(all_scenes, key=_scene_rank)
        full_indexes = {scene["scene_id"]: index for index, scene in enumerate(ranked_scenes, 1)}

        tiles = (plan.get("grid") or {}).get("tiles")
        if not isinstance(tiles, list):
            raise ValueError("ARCHIVE_TILE_REPLAY_PLAN_INVALID")
        tile_matches = [tile for tile in tiles if isinstance(tile, dict) and tile.get("tile_id") == tile_id]
        if len(tile_matches) != 1:
            raise ValueError("ARCHIVE_TILE_REPLAY_TILE_NOT_UNIQUE")
        tile = tile_matches[0]
        tile_json_path = month_root + tile_id + ".json"
        tile_metadata, _ = _verified_json(archive, tile_json_path)
        summary = tile_metadata.get("summary") or {}
        if summary.get("tile_id") != tile_id:
            raise ValueError("ARCHIVE_TILE_REPLAY_TILE_METADATA_INVALID")
        sources = summary.get("sources")
        if not isinstance(sources, list):
            raise ValueError("ARCHIVE_TILE_REPLAY_SOURCES_INVALID")
        expected_sources = {}
        for source in sources:
            scene_id = source.get("scene_id") if isinstance(source, dict) else None
            if (not isinstance(scene_id, str) or scene_id in expected_sources
                    or scene_id not in scene_by_id):
                raise ValueError("ARCHIVE_TILE_REPLAY_SOURCE_INVALID")
            scene = scene_by_id[scene_id]
            if (source.get("source_index") != full_indexes[scene_id]
                    or source.get("metadata_sha256") != scene.get("metadata_sha256")
                    or source.get("acquisition_datetime") != scene.get("acquisition_datetime")
                    or type(source.get("selected_pixels")) is not int
                    or source["selected_pixels"] <= 0):
                raise ValueError("ARCHIVE_TILE_REPLAY_SOURCE_INVALID")
            expected_sources[scene_id] = source

        raster_bytes = archive.read(month_root + tile_id + ".tif")
        if hashlib.sha256(raster_bytes).hexdigest() != tile_metadata.get("raster_sha256"):
            raise ValueError("ARCHIVE_TILE_REPLAY_RASTER_CHECKSUM_MISMATCH")
        with MemoryFile(raster_bytes) as memory, memory.open() as raster:
            if (raster.count != 2 or raster.dtypes != ("uint16", "uint16")
                    or raster.width != tile.get("width") or raster.height != tile.get("height")
                    or str(raster.crs) != str(tile.get("crs"))
                    or not np.allclose(tuple(raster.transform)[:6], tile.get("transform", []),
                                       rtol=0, atol=1e-8)):
                raise ValueError("ARCHIVE_TILE_REPLAY_GRID_INVALID")
            archived_classification, archived_source_index = raster.read(1), raster.read(2)

        if not sources:
            quality_state = summary.get("quality_state")
            explicitly_unobserved = (
                quality_state == "NO_DATA"
                or (
                    quality_state == "ICE_LIMITED"
                    and type(summary.get("ice_unresolved_pixels")) is int
                    and summary["ice_unresolved_pixels"] > 0
                    and isinstance(summary.get("quality_flags"), list)
                    and "ICE_LIMITED" in summary["quality_flags"]
                )
            )
            no_data = (
                explicitly_unobserved
                and summary.get("failed_scenes") == []
                and type(summary.get("valid_pixels")) is int
                and summary["valid_pixels"] == 0
                and type(summary.get("water_pixels")) is int
                and summary["water_pixels"] == 0
                and summary.get("water_area_km2", "missing") is None
                and type(summary.get("unknown_pixels")) is int
                and summary["unknown_pixels"] == int(np.count_nonzero(archived_classification == 0))
                and np.all(np.isin(archived_classification, (0, 255)))
                and not np.any(archived_source_index)
            )
            if not no_data:
                raise ValueError("ARCHIVE_TILE_REPLAY_EMPTY_SOURCE_TILE_NOT_EMPTY")
            return {
                "status": "PASS",
                "archive_sha256": archive_sha256,
                "catalogue_sha256": hashlib.sha256(catalogue_raw).hexdigest(),
                "job_id": job_id,
                "month": month,
                "tile_id": tile_id,
                "checked_pixels": int(archived_classification.size),
                "classification_exact_match": True,
                "source_index_exact_match": True,
                "replayed_sources": [],
                "scientific_validation": "COMPUTED_UNVALIDATED",
                "interpretation": "NO_SOURCE_WINDOWS_UNOBSERVED_TILE_ONLY",
            }

        selected_scenes = [scene for scene in all_scenes if scene["scene_id"] in expected_sources]
        replay = composite_tile(tile, selected_scenes, reader=reader) if reader else composite_tile(tile, selected_scenes)
        failed_scenes = replay["summary"].get("failed_scenes") or []
        if failed_scenes:
            diagnostics = []
            for failure in failed_scenes:
                code = failure.get("error_code")
                stage = failure.get("stage")
                if (isinstance(code, str) and re.fullmatch(r"[A-Z0-9_]{1,64}", code)
                        and isinstance(stage, str) and re.fullmatch(r"[A-Z0-9_]{1,64}", stage)):
                    diagnostics.append(f"{code}@{stage}")
            suffix = ":" + ",".join(sorted(set(diagnostics))) if diagnostics else ""
            raise ValueError(
                "ARCHIVE_TILE_REPLAY_SOURCE_READ_FAILURE:"
                + str(len(failed_scenes)) + suffix
            )
        classification = replay["classification"]
        if not np.array_equal(classification, archived_classification):
            raise ValueError("ARCHIVE_TILE_REPLAY_CLASSIFICATION_MISMATCH")

        local_order = sorted(selected_scenes, key=_scene_rank)
        remapped_source_index = np.zeros_like(replay["source_index"], dtype="uint16")
        for local_index, scene in enumerate(local_order, 1):
            remapped_source_index[replay["source_index"] == local_index] = expected_sources[scene["scene_id"]]["source_index"]
        if not np.array_equal(remapped_source_index, archived_source_index):
            raise ValueError("ARCHIVE_TILE_REPLAY_SOURCE_INDEX_MISMATCH")

        replayed_sources = []
        replay_by_id = {source["scene_id"]: source for source in replay["summary"]["sources"]}
        if set(replay_by_id) != set(expected_sources):
            raise ValueError("ARCHIVE_TILE_REPLAY_SOURCE_SET_MISMATCH")
        for scene_id, expected in expected_sources.items():
            actual = replay_by_id[scene_id]
            if (actual.get("selected_pixels") != expected["selected_pixels"]
                    or actual.get("metadata_sha256") != expected["metadata_sha256"]
                    or actual.get("acquisition_datetime") != expected["acquisition_datetime"]):
                raise ValueError("ARCHIVE_TILE_REPLAY_SOURCE_SUMMARY_MISMATCH")
            replayed_sources.append({
                "scene_id": scene_id,
                "source_index": expected["source_index"],
                "selected_pixels": actual["selected_pixels"],
                "reader_window_sha256": actual["reader_window_sha256"],
            })

    return {
        "status": "PASS",
        "archive_sha256": archive_sha256,
        "catalogue_sha256": hashlib.sha256(catalogue_raw).hexdigest(),
        "job_id": job_id,
        "month": month,
        "tile_id": tile_id,
        "checked_pixels": int(archived_classification.size),
        "classification_exact_match": True,
        "source_index_exact_match": True,
        "replayed_sources": sorted(replayed_sources, key=lambda row: row["source_index"]),
        "scientific_validation": "COMPUTED_UNVALIDATED",
        "interpretation": "SINGLE_TILE_SOURCE_REPLAY_NOT_FULL_MONTH_OR_INDEPENDENT_VALIDATION",
    }


def replay_archived_month(archive_path: Path, job_id: str, month: str, *,
                          reader=None, max_tiles: int = 200, workers: int = 1) -> dict:
    """Replay every tile in one planned month with bounded independent workers."""
    archive_path = Path(archive_path)
    if (not archive_path.is_file() or not JOB_ID.fullmatch(job_id)
            or not MONTH.fullmatch(month) or type(max_tiles) is not int
            or not 1 <= max_tiles <= 200
            or type(workers) is not int or not 1 <= workers <= 4):
        if type(workers) is not int or not 1 <= workers <= 4:
            raise ValueError("ARCHIVE_TILE_REPLAY_WORKER_COUNT_INVALID")
        raise ValueError("ARCHIVE_TILE_REPLAY_ARGUMENT_INVALID")
    digest = hashlib.sha256()
    with archive_path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    archive_sha256 = digest.hexdigest()

    with zipfile.ZipFile(archive_path) as archive:
        root = f"{PREFIX}{job_id}"
        plan, _ = _verified_json(archive, root + "/plan.json")
        if month not in plan.get("months", []):
            raise ValueError("ARCHIVE_TILE_REPLAY_MONTH_NOT_PLANNED")
        tile_rows = (plan.get("grid") or {}).get("tiles")
        if not isinstance(tile_rows, list) or not tile_rows:
            raise ValueError("ARCHIVE_TILE_REPLAY_PLAN_INVALID")
        tile_ids = [row.get("tile_id") if isinstance(row, dict) else None for row in tile_rows]
        if (any(not isinstance(value, str) or not TILE_ID.fullmatch(value) for value in tile_ids)
                or len(tile_ids) != len(set(tile_ids))):
            raise ValueError("ARCHIVE_TILE_REPLAY_PLAN_INVALID")
        if len(tile_ids) > max_tiles:
            raise ValueError("ARCHIVE_TILE_REPLAY_TILE_BUDGET_EXCEEDED")
        result_doc, _ = _verified_json(archive, f"{root}/months/{month}/result.json")
        result_summary = result_doc.get("summary") or {}
        mask_tiles = result_summary.get("target_mask_tiles")
        if (result_doc.get("job_id") != job_id or result_doc.get("month") != month
                or not isinstance(mask_tiles, list)
                or len(mask_tiles) != len(tile_ids)
                or {row.get("tile_id") for row in mask_tiles if isinstance(row, dict)} != set(tile_ids)):
            raise ValueError("ARCHIVE_TILE_REPLAY_MONTH_RESULT_INVALID")
        if workers == 1:
            results = [replay_archived_tile(
                archive_path, job_id, month, tile_id, reader=reader,
                _archive=archive, _archive_sha256=archive_sha256,
            ) for tile_id in tile_ids]
        else:
            # Every worker opens its own ZIP handle and owns its thread-local
            # GDAL dataset cache. map() preserves plan order in the receipt.
            with ThreadPoolExecutor(max_workers=min(workers, len(tile_ids)),
                                    thread_name_prefix="source-replay-tile") as pool:
                results = list(pool.map(
                    lambda tile_id: replay_archived_tile(
                        archive_path, job_id, month, tile_id, reader=reader,
                        _archive_sha256=archive_sha256,
                    ), tile_ids,
                ))

    return {
        "status": "PASS",
        "archive_sha256": archive_sha256,
        "job_id": job_id,
        "month": month,
        "expected_tiles": len(tile_ids),
        "checked_tiles": len(results),
        "classification_exact_tiles": sum(row["classification_exact_match"] for row in results),
        "source_index_exact_tiles": sum(row["source_index_exact_match"] for row in results),
        "checked_pixels": sum(row["checked_pixels"] for row in results),
        "scene_tile_links": sum(len(row["replayed_sources"]) for row in results),
        "replayed_sources": [
            {"tile_id": row["tile_id"], **source}
            for row in results for source in row["replayed_sources"]
        ],
        "scientific_validation": "COMPUTED_UNVALIDATED",
        "interpretation": "FULL_ONE_MONTH_REPLAY_NOT_FULL_ARCHIVE_OR_INDEPENDENT_VALIDATION",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--job-id", required=True)
    parser.add_argument("--month", required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--tile-id")
    mode.add_argument("--all-tiles", action="store_true")
    parser.add_argument("--max-tiles", type=int, default=200)
    parser.add_argument("--output", type=Path,
                        help="create a JSON evidence receipt; an existing path is never overwritten")
    args = parser.parse_args(argv)
    try:
        if args.all_tiles:
            result = replay_archived_month(
                args.archive, args.job_id, args.month, max_tiles=args.max_tiles,
            )
        else:
            result = replay_archived_tile(args.archive, args.job_id, args.month, args.tile_id)
    except (OSError, KeyError, zipfile.BadZipFile, ValueError) as exc:
        code = str(exc) if isinstance(exc, ValueError) and str(exc).startswith("ARCHIVE_") else type(exc).__name__
        print(json.dumps({"status": "FAIL", "error": code}, sort_keys=True))
        return 1
    try:
        if args.output is not None:
            write_receipt(args.output, result)
    except OSError as exc:
        print(json.dumps({"status": "FAIL", "error": type(exc).__name__}, sort_keys=True))
        return 1
    print(json.dumps(result, ensure_ascii=True, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
