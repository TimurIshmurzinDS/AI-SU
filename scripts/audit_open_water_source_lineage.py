"""Audit per-pixel Sentinel-2 source lineage in an immutable open-water ZIP."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path, PurePosixPath
import re
import sys
import zipfile

import numpy as np
from rasterio.io import MemoryFile


PREFIX = "AI-SU_OPEN_WATER/archive/"
JOB_ID = re.compile(r"open-s2-[A-Za-z0-9_-]{1,80}\Z")
MONTH = re.compile(r"20\d{2}-(0[1-9]|1[0-2])\Z")
WINDOW_SCHEMA = "ai-su-resampled-reader-window/v1"


def _canonical_sha(document: dict) -> str:
    return hashlib.sha256(json.dumps(
        document, sort_keys=True, separators=(",", ":"), allow_nan=False,
    ).encode()).hexdigest()


def _verified_json(archive: zipfile.ZipFile, name: str) -> tuple[dict, bytes]:
    raw = archive.read(name)
    try:
        document = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ValueError("SOURCE_LINEAGE_JSON_INVALID:" + name) from exc
    if not isinstance(document, dict):
        raise ValueError("SOURCE_LINEAGE_JSON_INVALID:" + name)
    checksum = document.pop("_sha256", None)
    if not isinstance(checksum, str) or checksum != _canonical_sha(document):
        raise ValueError("SOURCE_LINEAGE_METADATA_CHECKSUM_MISMATCH:" + name)
    return document, raw


def _scene_rank(scene: dict) -> tuple[float, str, str]:
    cloud = scene.get("cloud_cover")
    rank_cloud = (float(cloud) if isinstance(cloud, (int, float))
                  and math.isfinite(cloud) else 101.0)
    return rank_cloud, str(scene.get("acquisition_datetime")), str(scene.get("scene_id"))


def _scene_record(scene_id: str, metadata_sha: str, acquired: str,
                  catalogue: dict, source_indexes: dict[int, dict]) -> tuple[dict, int]:
    scene = catalogue.get(scene_id)
    if scene is None:
        raise ValueError("SOURCE_LINEAGE_SCENE_NOT_IN_CATALOGUE:" + scene_id)
    if (scene.get("metadata_sha256") != metadata_sha
            or scene.get("acquisition_datetime") != acquired):
        raise ValueError("SOURCE_LINEAGE_SCENE_METADATA_MISMATCH:" + scene_id)
    matching = [index for index, candidate in source_indexes.items()
                if candidate.get("scene_id") == scene_id]
    if len(matching) != 1:
        raise ValueError("SOURCE_LINEAGE_SOURCE_INDEX_INVALID:" + scene_id)
    return scene, matching[0]


def audit_month_source_lineage(archive: zipfile.ZipFile, job_id: str, month: str,
                               plan: dict, result_summary: dict) -> dict:
    """Check catalogue, aggregate and per-tile source indices for one month."""
    if not JOB_ID.fullmatch(job_id) or not MONTH.fullmatch(month):
        raise ValueError("SOURCE_LINEAGE_ARGUMENT_INVALID")
    month_root = f"{PREFIX}{job_id}/months/{month}/"
    catalogue_document, _ = _verified_json(archive, month_root + "catalogue.json")
    scene_rows = catalogue_document.get("scenes")
    if not isinstance(scene_rows, list):
        raise ValueError("SOURCE_LINEAGE_CATALOGUE_INVALID")
    scenes = {}
    for scene in scene_rows:
        scene_id = scene.get("scene_id") if isinstance(scene, dict) else None
        if not isinstance(scene_id, str) or not scene_id or scene_id in scenes:
            raise ValueError("SOURCE_LINEAGE_CATALOGUE_SCENE_DUPLICATE_OR_INVALID")
        scenes[scene_id] = scene
    ordered = sorted(scene_rows, key=_scene_rank)
    source_indexes = {index: scene for index, scene in enumerate(ordered, 1)}
    scene_to_index = {scene["scene_id"]: index for index, scene in source_indexes.items()}

    tiles = (plan.get("grid") or {}).get("tiles")
    if not isinstance(tiles, list) or not tiles:
        raise ValueError("SOURCE_LINEAGE_TILE_PLAN_INVALID")
    mask_tiles = result_summary.get("target_mask_tiles")
    if (not isinstance(mask_tiles, list)
            or {row.get("tile_id") for row in mask_tiles if isinstance(row, dict)}
            != {tile.get("tile_id") for tile in tiles if isinstance(tile, dict)}
            or len(mask_tiles) != len(tiles)):
        raise ValueError("SOURCE_LINEAGE_MASK_TILE_SET_INVALID")

    used_pixels: Counter[str] = Counter()
    used_metadata: dict[str, tuple[str, str]] = {}
    reader_windows: dict[str, dict[str, str]] = {}
    missing_reader_windows: list[tuple[str, str]] = []
    window_evidence_seen = False
    checked_tiles = reader_window_links = selected_pixels_total = 0
    for tile in tiles:
        tile_id = tile.get("tile_id")
        if not isinstance(tile_id, str) or not tile_id:
            raise ValueError("SOURCE_LINEAGE_TILE_ID_INVALID")
        metadata, _ = _verified_json(archive, month_root + tile_id + ".json")
        tile_summary = metadata.get("summary") or {}
        if tile_summary.get("tile_id") != tile_id:
            raise ValueError("SOURCE_LINEAGE_TILE_METADATA_INVALID:" + tile_id)
        raster_bytes = archive.read(month_root + tile_id + ".tif")
        if hashlib.sha256(raster_bytes).hexdigest() != metadata.get("raster_sha256"):
            raise ValueError("SOURCE_LINEAGE_RASTER_CHECKSUM_MISMATCH:" + tile_id)

        tile_sources = tile_summary.get("sources")
        if not isinstance(tile_sources, list):
            raise ValueError("SOURCE_LINEAGE_TILE_SOURCES_INVALID:" + tile_id)
        by_index: dict[int, dict] = {}
        for source in tile_sources:
            index = source.get("source_index") if isinstance(source, dict) else None
            scene_id = source.get("scene_id") if isinstance(source, dict) else None
            if isinstance(scene_id, str) and scene_id not in scenes:
                raise ValueError("SOURCE_LINEAGE_SCENE_NOT_IN_CATALOGUE:" + scene_id)
            if (type(index) is not int or index < 1 or index > len(ordered)
                    or index in by_index or not isinstance(scene_id, str)
                    or scene_to_index.get(scene_id) != index):
                raise ValueError("SOURCE_LINEAGE_SOURCE_INDEX_INVALID:" + tile_id)
            acquired = source.get("acquisition_datetime")
            metadata_sha = source.get("metadata_sha256")
            scene = scenes.get(scene_id)
            if (scene is None or scene.get("metadata_sha256") != metadata_sha
                    or scene.get("acquisition_datetime") != acquired):
                raise ValueError("SOURCE_LINEAGE_SCENE_METADATA_MISMATCH:" + scene_id)
            count = source.get("selected_pixels")
            if type(count) is not int or count <= 0:
                raise ValueError("SOURCE_LINEAGE_SELECTED_PIXEL_COUNT_INVALID:" + scene_id)
            has_window_schema = "reader_window_schema" in source
            has_window_sha = "reader_window_sha256" in source
            if has_window_schema != has_window_sha:
                raise ValueError("SOURCE_LINEAGE_READER_WINDOW_INVALID:" + scene_id)
            if has_window_schema:
                window_evidence_seen = True
                if (source.get("reader_window_schema") != WINDOW_SCHEMA
                        or not re.fullmatch(r"[0-9a-f]{64}", str(source.get("reader_window_sha256", "")))):
                    raise ValueError("SOURCE_LINEAGE_READER_WINDOW_INVALID:" + scene_id)
            by_index[index] = source
            used_pixels[scene_id] += count
            used_metadata[scene_id] = (metadata_sha, acquired)
            if has_window_schema:
                reader_windows.setdefault(scene_id, {})[tile_id] = source["reader_window_sha256"]
                reader_window_links += 1
            else:
                missing_reader_windows.append((tile_id, scene_id))
            selected_pixels_total += count

        with MemoryFile(raster_bytes) as memory:
            with memory.open() as raster:
                if (raster.count != 2 or raster.dtypes != ("uint16", "uint16")
                        or raster.width != tile.get("width") or raster.height != tile.get("height")
                        or str(raster.crs) != str(tile.get("crs"))
                        or not np.allclose(tuple(raster.transform)[:6], tile.get("transform", []),
                                           rtol=0, atol=1e-8)):
                    raise ValueError("SOURCE_LINEAGE_RASTER_GRID_INVALID:" + tile_id)
                classification = raster.read(1)
                source_index_band = raster.read(2)
        values, counts = np.unique(source_index_band, return_counts=True)
        observed = {int(value): int(count) for value, count in zip(values, counts)}
        if set(observed) - ({0} | set(by_index)):
            raise ValueError("SOURCE_LINEAGE_RASTER_INDEX_UNMAPPED:" + tile_id)
        for index, source in by_index.items():
            if observed.get(index, 0) != source["selected_pixels"]:
                raise ValueError("SOURCE_LINEAGE_PIXEL_COUNT_MISMATCH:" + tile_id)
        if np.any((source_index_band > 0) & ~np.isin(classification, [1, 2])):
            raise ValueError("SOURCE_LINEAGE_CLASS_INDEX_MISMATCH:" + tile_id)
        checked_tiles += 1

    if window_evidence_seen and missing_reader_windows:
        tile_id, scene_id = missing_reader_windows[0]
        raise ValueError("SOURCE_LINEAGE_READER_WINDOW_EVIDENCE_INCOMPLETE:" + scene_id + ":" + tile_id)

    aggregate_sources = result_summary.get("sources")
    if not isinstance(aggregate_sources, list):
        raise ValueError("SOURCE_LINEAGE_AGGREGATE_SOURCES_INVALID")
    aggregate_by_scene = {}
    for source in aggregate_sources:
        scene_id = source.get("scene_id") if isinstance(source, dict) else None
        if not isinstance(scene_id, str) or scene_id in aggregate_by_scene:
            raise ValueError("SOURCE_LINEAGE_AGGREGATE_SCENE_DUPLICATE_OR_INVALID")
        aggregate_by_scene[scene_id] = source
    if set(aggregate_by_scene) != set(used_pixels):
        raise ValueError("SOURCE_LINEAGE_AGGREGATE_SCENE_SET_MISMATCH")
    tile_order = [tile["tile_id"] for tile in tiles]
    for scene_id, count in used_pixels.items():
        aggregate = aggregate_by_scene[scene_id]
        metadata_sha, acquired = used_metadata[scene_id]
        aggregate_has_windows = ("reader_window_schema" in aggregate or "reader_windows" in aggregate)
        if aggregate_has_windows != window_evidence_seen:
            raise ValueError("SOURCE_LINEAGE_READER_WINDOW_EVIDENCE_INCOMPLETE:" + scene_id)
        expected_windows = ([
            {"tile_id": tile_id, "sha256": reader_windows[scene_id][tile_id]}
            for tile_id in tile_order if tile_id in reader_windows.get(scene_id, {})
        ] if window_evidence_seen else None)
        if (aggregate.get("metadata_sha256") != metadata_sha
                or aggregate.get("acquisition_datetime") != acquired
                or aggregate.get("selected_pixels") != count
                or (window_evidence_seen and (
                    aggregate.get("reader_window_schema") != WINDOW_SCHEMA
                    or aggregate.get("reader_windows") != expected_windows
                ))):
            raise ValueError("SOURCE_LINEAGE_AGGREGATE_MISMATCH:" + scene_id)

    return {
        "checked_tiles": checked_tiles,
        "checked_scene_month_links": len(used_pixels),
        "selected_source_pixels": selected_pixels_total,
        "reader_window_links": reader_window_links,
        "reader_window_evidence": "PRESENT" if window_evidence_seen else "ABSENT",
    }


def audit_archive(path: Path, *, job_id_filter: str | None = None,
                  month_filter: str | None = None) -> dict:
    path = Path(path)
    if not path.is_file():
        raise ValueError("SOURCE_LINEAGE_ARCHIVE_NOT_FOUND")
    if job_id_filter and not JOB_ID.fullmatch(job_id_filter):
        raise ValueError("SOURCE_LINEAGE_ARGUMENT_INVALID")
    if month_filter and not MONTH.fullmatch(month_filter):
        raise ValueError("SOURCE_LINEAGE_ARGUMENT_INVALID")
    result = {
        "status": "FAIL", "archive": str(path), "archive_sha256": None,
        "checked_jobs": 0, "checked_months": 0, "checked_tiles": 0,
        "checked_scene_month_links": 0, "selected_source_pixels": 0,
        "reader_window_links": 0, "scientific_validation": "COMPUTED_UNVALIDATED",
        "reader_window_evidence_months": {"PRESENT": 0, "ABSENT": 0},
        "failures": [],
    }
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    result["archive_sha256"] = digest.hexdigest()
    try:
        with zipfile.ZipFile(path) as archive:
            names = set(archive.namelist())
            plan_paths = sorted(name for name in names
                                if name.startswith(PREFIX) and name.endswith("/plan.json"))
            job_ids = [PurePosixPath(name).parent.name for name in plan_paths]
            if job_id_filter:
                job_ids = [job for job in job_ids if job == job_id_filter]
            if not job_ids:
                raise ValueError("SOURCE_LINEAGE_NO_JOBS")
            for job_id in job_ids:
                plan_name = f"{PREFIX}{job_id}/plan.json"
                plan, plan_bytes = _verified_json(archive, plan_name)
                result["checked_jobs"] += 1
                months = plan.get("months")
                if not isinstance(months, list):
                    raise ValueError("SOURCE_LINEAGE_PLAN_MONTHS_INVALID:" + job_id)
                selected_months = [month for month in months
                                   if month_filter is None or month == month_filter]
                if month_filter and month_filter not in months:
                    continue
                for month in selected_months:
                    if not MONTH.fullmatch(month):
                        raise ValueError("SOURCE_LINEAGE_PLAN_MONTH_INVALID:" + job_id)
                    root = f"{PREFIX}{job_id}/months/{month}/"
                    summary_doc, _ = _verified_json(archive, root + "result.json")
                    if (summary_doc.get("job_id") != job_id or summary_doc.get("month") != month
                            or summary_doc.get("plan_sha256") != hashlib.sha256(plan_bytes).hexdigest()):
                        raise ValueError("SOURCE_LINEAGE_MONTH_RESULT_INVALID:" + job_id + ":" + month)
                    counts = audit_month_source_lineage(
                        archive, job_id, month, plan, summary_doc.get("summary") or {},
                    )
                    result["checked_months"] += 1
                    result["reader_window_evidence_months"][counts["reader_window_evidence"]] += 1
                    for key in ("checked_tiles", "checked_scene_month_links", "selected_source_pixels", "reader_window_links"):
                        result[key] += counts[key]
    except (OSError, KeyError, zipfile.BadZipFile, RuntimeError, json.JSONDecodeError, ValueError) as exc:
        result["failures"].append(str(exc))
    result["status"] = "PASS" if not result["failures"] else "FAIL"
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--job-id")
    parser.add_argument("--month")
    args = parser.parse_args(argv)
    result = audit_archive(args.archive, job_id_filter=args.job_id, month_filter=args.month)
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
