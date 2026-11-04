"""Explicit, restartable open-archive jobs, separate from bounded EO imports.

CLI only: no background download is triggered by a chat/read request. Results
are evidence artifacts, NOT automatically published scientific measurements.
"""
from __future__ import annotations

import argparse
import calendar
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date, datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import time

import numpy as np

from .full_extent import (METHOD_VERSION, associate_target_water, composite_tile, plan_full_extent,
                          read_scene_on_grid, summarize_full_extent, _clear_source_cache)
from .open_archive import OpenArchive, normalize_open_scene
from .aoi_registry import job_provenance, load_registry, select_component


_OUTPUT_GUARD = ContextVar('archive_output_guard', default=None)


@contextmanager
def output_budget(root, *, max_bytes):
    """Opt-in serial campaign guard, including pending atomic-file bytes.

    This bounds logical bytes written by these archive writers, not filesystem
    allocation or network transfer. Campaign execution is deliberately serial.
    Legacy jobs outside this context keep their unchanged write semantics.
    """
    root = Path(root).resolve()
    if type(max_bytes) is not int or max_bytes < 1:
        raise ValueError('ARCHIVE_OUTPUT_BUDGET_INVALID')
    def guard(destination, additional):
        destination = Path(destination)
        if destination.is_symlink() or not destination.resolve().is_relative_to(root):
            raise ValueError('ARCHIVE_OUTPUT_BUDGET_PATH_INVALID')
        used = 0
        for entry in root.rglob('*'):
            if entry.is_symlink():
                raise ValueError('ARCHIVE_OUTPUT_BUDGET_SYMLINK_INVALID')
            if entry.is_file():
                used += entry.stat().st_size
        if used + additional > max_bytes:
            raise ValueError('ARCHIVE_OUTPUT_BUDGET_EXCEEDED')
    token = _OUTPUT_GUARD.set(guard)
    try:
        yield
    finally:
        _OUTPUT_GUARD.reset(token)


def _guard_output(destination, additional):
    guard = _OUTPUT_GUARD.get()
    if guard is not None:
        guard(destination, additional)


def _encoded(document):
    return json.dumps(document, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _sha(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _atomic_json(path, document):
    payload = dict(document)
    payload["_sha256"] = hashlib.sha256(_encoded(document)).hexdigest()
    encoded = _encoded(payload)
    _guard_output(path, len(encoded))
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".pending-", suffix=".json", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def _load(path):
    document = json.loads(path.read_text(encoding="utf-8"))
    checksum = document.pop("_sha256", None)
    if checksum != hashlib.sha256(_encoded(document)).hexdigest():
        raise ValueError("ARCHIVE_JOB_CHECKSUM_MISMATCH")
    return document


@contextmanager
def job_lock(path):
    """OS-owned advisory lock: a crashed process does not leave a stale PID lock."""
    with (Path(path) / ".worker.lock").open("a+b") as stream:
        if stream.tell() == 0:
            stream.write(b"0")
            stream.flush()
        stream.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise ValueError("ARCHIVE_JOB_ALREADY_RUNNING") from None
        try:
            yield
        finally:
            stream.seek(0)
            if os.name == "nt":
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


def create_job(root, *, geometry, start, end, provenance, resolution_m=30, tile_pixels=600,
               max_output_bytes=8_000_000_000, max_scenes_per_month=500,
               threshold=0., minimum_coverage=.95,
               target_association="ALL_CLASSIFIED_WATER_WITHIN_AOI",
               reference_seed=None):
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    if (last < first or (last - first).days > 366 * 5 or last > date.today()
            or not isinstance(provenance, dict) or not provenance.get("source")
            or not provenance.get("scope")):
        raise ValueError("ARCHIVE_JOB_PERIOD_OR_PROVENANCE_INVALID")
    if (type(max_output_bytes) is not int or not 1 <= max_output_bytes <= 100_000_000_000
            or type(max_scenes_per_month) is not int or not 1 <= max_scenes_per_month <= 5000
            or not -1 <= threshold <= 1 or not 0 < minimum_coverage <= 1):
        raise ValueError("ARCHIVE_JOB_BUDGET_OR_PARAMETERS_INVALID")
    if target_association not in {"ALL_CLASSIFIED_WATER_WITHIN_AOI", "CONNECTED_TO_REFERENCE_SEED"}:
        raise ValueError("ARCHIVE_JOB_TARGET_ASSOCIATION_INVALID")
    if target_association == "CONNECTED_TO_REFERENCE_SEED":
        if not isinstance(reference_seed, dict) or not reference_seed.get("geometry"):
            raise ValueError("ARCHIVE_JOB_REFERENCE_SEED_REQUIRED")
        seed_checksum = hashlib.sha256(_encoded(reference_seed["geometry"])).hexdigest()
        if seed_checksum != reference_seed.get("geometry_sha256"):
            raise ValueError("ARCHIVE_JOB_REFERENCE_SEED_CHECKSUM_MISMATCH")
    elif reference_seed is not None:
        raise ValueError("ARCHIVE_JOB_REFERENCE_SEED_NOT_ALLOWED")
    months = []
    cursor = first.replace(day=1)
    while cursor <= last:
        months.append(cursor.strftime("%Y-%m"))
        cursor = date(cursor.year + (cursor.month == 12), cursor.month % 12 + 1, 1)
    grid = plan_full_extent(geometry, resolution_m=resolution_m, tile_pixels=tile_pixels)
    # Conservative upper estimate for two uint16 bands plus per-tile metadata,
    # and bounded raw STAC metadata per month. HTTP transfer is not an estimate.
    estimate = len(months) * (sum(t["width"] * t["height"] * 5 + 1_000_000 for t in grid["tiles"])
                              + max_scenes_per_month * 40_000)
    if estimate > max_output_bytes:
        raise ValueError("ARCHIVE_JOB_OUTPUT_BUDGET_EXCEEDED")
    document = {"schema": "open-archive-job/v1",
                "reader_window_schema": "ai-su-resampled-reader-window/v1",
                "grid": grid, "start": start, "end": end,
                "months": months, "provenance": provenance, "threshold": threshold,
                "minimum_coverage": minimum_coverage, "max_output_bytes": max_output_bytes,
                "max_scenes_per_month": max_scenes_per_month, "estimated_output_bytes": estimate,
                "provider": "earth_search_open", "collection": "sentinel-2-l2a",
                "target_association": target_association, "reference_seed": reference_seed}
    identity = hashlib.sha256(_encoded(document)).hexdigest()[:24]
    path = Path(root).resolve() / f"open-s2-{identity}"
    if path.exists():
        if _load(path / "plan.json") != json.loads(_encoded(document)):
            raise ValueError("ARCHIVE_JOB_EXISTING_PLAN_MISMATCH")
        return path
    path.mkdir(parents=True)
    _atomic_json(path / "plan.json", document)
    _state(path, "PLANNED")
    return path


def create_job_from_component(root, *, component, start, end, registry=None, **parameters):
    """Create a job only from an explicitly selected, versioned analysis AOI."""
    if component.get("geometry_role") not in {"SEARCH_ENVELOPE", "ANALYTICAL_BOUNDARY"}:
        raise ValueError("ARCHIVE_JOB_REQUIRES_ANALYTICAL_OR_SEARCH_AOI")
    geometry = component.get("geometry")
    checksum = hashlib.sha256(_encoded(geometry)).hexdigest()
    if checksum != component.get("geometry_sha256"):
        raise ValueError("ARCHIVE_JOB_AOI_CHECKSUM_MISMATCH")
    provenance = job_provenance(component)
    if not provenance.get("source") or not provenance.get("scope"):
        raise ValueError("ARCHIVE_JOB_AOI_PROVENANCE_INVALID")
    policy = component.get("analysis_policy") or {
        "target_association": "ALL_CLASSIFIED_WATER_WITHIN_AOI"
    }
    association = policy.get("target_association")
    reference_seed = None
    if association == "CONNECTED_TO_REFERENCE_SEED":
        if registry is None:
            raise ValueError("ARCHIVE_JOB_REFERENCE_REGISTRY_REQUIRED")
        reference = select_component(registry, component_id=policy.get("reference_component_id"))
        if (reference.get("geometry_role") != "PHYSICAL_REFERENCE_GEOMETRY"
                or not reference.get("complete_reference_geometry")):
            raise ValueError("ARCHIVE_JOB_REFERENCE_COMPONENT_INVALID")
        reference_seed = {
            "component_id": reference["component_id"],
            "geometry": reference["geometry"],
            "geometry_sha256": reference["geometry_sha256"],
        }
    return create_job(root, geometry=geometry, start=start, end=end,
                      provenance=provenance, target_association=association,
                      reference_seed=reference_seed, **parameters)


def _state(path, state, **extra):
    _atomic_json(path / "status.json", {"state": state, "updated_at": datetime.now(timezone.utc).isoformat(), **extra})


def _checkpoint(path, month, tile, *, reader_window_schema=None):
    stem = path / "months" / month / tile["tile_id"]
    try:
        document = _load(stem.with_suffix(".json"))
        if (document["summary"]["tile_id"] != tile["tile_id"]
                or _sha(stem.with_suffix(".tif")) != document["raster_sha256"]):
            return None
        summary = document["summary"]
        if reader_window_schema is not None:
            sources = summary.get("sources")
            if not isinstance(sources, list):
                return None
            for source in sources:
                if not isinstance(source, dict):
                    return None
                fingerprint = source.get("reader_window_sha256")
                if (source.get("reader_window_schema") != reader_window_schema
                        or not isinstance(fingerprint, str)
                        or not re.fullmatch(r"[0-9a-f]{64}", fingerprint)):
                    return None
        return summary
    except (OSError, ValueError, KeyError):
        return None


def _repair_improves_checkpoint(existing: dict, candidate: dict) -> bool:
    """Require Pareto improvement so a provider outage cannot degrade evidence."""
    old_failures = len(existing.get("failed_scenes") or [])
    new_failures = len(candidate.get("failed_scenes") or [])
    old_coverage = float(existing.get("valid_pixel_fraction") or 0.0)
    new_coverage = float(candidate.get("valid_pixel_fraction") or 0.0)
    tolerance = 1e-12
    no_worse = (new_failures <= old_failures
                and new_coverage + tolerance >= old_coverage)
    strictly_better = (new_failures < old_failures
                       or new_coverage > old_coverage + tolerance)
    return no_worse and strictly_better


def _has_mass_transient_scene_outage(summary: dict) -> bool:
    """Detect provider-wide read loss; never seal it as a completed month."""
    failed = len(summary.get("failed_scenes") or [])
    used = len(summary.get("sources") or [])
    return failed >= 3 and failed / max(1, failed + used) >= 0.20


def job_status(path):
    path = Path(path)
    plan, status = _load(path / "plan.json"), _load(path / "status.json")
    completed = sum(_checkpoint(path, month, tile,
                                reader_window_schema=plan.get("reader_window_schema")) is not None
                    for month in plan["months"] for tile in plan["grid"]["tiles"])
    return {**status, "job_id": path.name, "months": plan["months"],
            "total_tile_tasks": len(plan["months"]) * plan["grid"]["tile_count"],
            "completed_tile_tasks": completed, "estimated_output_bytes": plan["estimated_output_bytes"],
            "scientific_validation": "COMPUTED_UNVALIDATED"}


def cancel_job(path):
    path = Path(path)
    _load(path / "plan.json")
    _atomic_json(path / "cancel.json", {"requested": True})


def _save_tile(path, tile, result):
    import rasterio
    from affine import Affine
    stem = path / tile["tile_id"]
    pending = path / f".{tile['tile_id']}.pending.tif"
    reserved = tile['width'] * tile['height'] * 6 + 1_000_000
    _guard_output(pending, reserved)
    try:
        with rasterio.open(pending, "w", driver="GTiff", width=tile["width"], height=tile["height"],
                           count=2, dtype="uint16", crs=tile["crs"], transform=Affine(*tile["transform"]),
                           compress="deflate") as raster:
            raster.write(result["classification"].astype("uint16"), 1)
            raster.write(result["source_index"], 2)
            raster.set_band_description(1, "classification: 0 unknown; 1 dry; 2 water; 255 outside")
            raster.set_band_description(2, "source index into deterministic monthly scene order")
            raster.update_tags(scientific_validation="COMPUTED_UNVALIDATED")
        if _OUTPUT_GUARD.get() is not None and pending.stat().st_size > reserved:
            raise ValueError('ARCHIVE_OUTPUT_BUDGET_RESERVATION_EXCEEDED')
        os.replace(pending, stem.with_suffix(".tif"))
        _atomic_json(stem.with_suffix(".json"), {"summary": result["summary"],
                                               "raster_sha256": _sha(stem.with_suffix(".tif"))})
    finally:
        if pending.exists():
            pending.unlink()


def _load_classification(folder, tile):
    import rasterio
    with rasterio.open(folder / f"{tile['tile_id']}.tif") as raster:
        values = raster.read(1)
    if values.shape != (tile["height"], tile["width"]):
        raise ValueError("ARCHIVE_JOB_CLASSIFICATION_SHAPE_MISMATCH")
    return values


def _save_target_mask(job_path, folder, tile, mask, classification):
    import rasterio
    from affine import Affine
    destination = folder / f"{tile['tile_id']}.target.tif"
    pending = folder / f".{tile['tile_id']}.target.pending.tif"
    reserved = tile['width'] * tile['height'] * 2 + 1_000_000
    _guard_output(pending, reserved)
    values = np.where(classification == 255, 255, np.asarray(mask, dtype="uint8")).astype("uint8")
    try:
        with rasterio.open(
            pending, "w", driver="GTiff", width=tile["width"], height=tile["height"],
            count=1, dtype="uint8", crs=tile["crs"], transform=Affine(*tile["transform"]),
            nodata=255, compress="deflate",
        ) as raster:
            raster.write(values, 1)
            raster.set_band_description(1, "target water mask: 0 not target water; 1 target water; 255 outside AOI")
            raster.update_tags(scientific_validation="COMPUTED_UNVALIDATED",
                               target_association="VERSIONED_JOB_PLAN")
        if _OUTPUT_GUARD.get() is not None and pending.stat().st_size > reserved:
            raise ValueError('ARCHIVE_OUTPUT_BUDGET_RESERVATION_EXCEEDED')
        os.replace(pending, destination)
    finally:
        if pending.exists():
            pending.unlink()
    return {"tile_id": tile["tile_id"],
            "relative_path": str(destination.relative_to(job_path)).replace("\\", "/"),
            "sha256": _sha(destination)}


def _verify_mask_entries(path: Path, month: str, entries: list[dict],
                         expected_tile_ids: set[str], *, error_prefix: str) -> None:
    if (len(entries) != len(expected_tile_ids)
            or {item.get("tile_id") for item in entries} != expected_tile_ids):
        raise ValueError(f"{error_prefix}_MASK_SET_INCOMPLETE")
    for item in entries:
        expected = Path("months") / month / f"{item.get('tile_id')}.target.tif"
        if Path(str(item.get("relative_path"))) != expected:
            raise ValueError(f"{error_prefix}_MASK_PATH_INVALID")
        target = (path / expected).resolve()
        if (not target.is_relative_to(path.resolve()) or not target.is_file()
                or _sha(target) != item.get("sha256")):
            raise ValueError(f"{error_prefix}_MASK_CHECKSUM_MISMATCH")


def _verify_reader_window_entries(path: Path, month: str, summary: dict, plan: dict, *, error_prefix: str) -> None:
    schema = plan.get("reader_window_schema")
    if schema is None:  # Immutable legacy plans predate input-window fingerprints.
        return
    expected_by_scene = {}
    for tile in plan["grid"]["tiles"]:
        stem = path / "months" / month / tile["tile_id"]
        raster_path = stem.with_suffix(".tif")
        try:
            sidecar = _load(stem.with_suffix(".json"))
        except (OSError, ValueError):
            sidecar = None
        expected_raster_hash = sidecar.get("raster_sha256") if isinstance(sidecar, dict) else None
        if (raster_path.is_file() and isinstance(expected_raster_hash, str)
                and _sha(raster_path) != expected_raster_hash):
            raise ValueError(f"{error_prefix}_CLASSIFICATION_CHECKSUM_MISMATCH")
        checkpoint = _checkpoint(path, month, tile, reader_window_schema=schema)
        if checkpoint is None:
            raise ValueError(f"{error_prefix}_READER_WINDOW_CHECKPOINT_INVALID")
        per_tile = set()
        for source in checkpoint.get("sources", []):
            scene_id = source.get("scene_id")
            fingerprint = source.get("reader_window_sha256")
            selected_pixels = source.get("selected_pixels")
            if (not isinstance(scene_id, str) or not scene_id or scene_id in per_tile
                    or source.get("reader_window_schema") != schema
                    or not isinstance(fingerprint, str)
                    or not re.fullmatch(r"[0-9a-f]{64}", fingerprint)
                    or type(selected_pixels) is not int or selected_pixels < 0):
                raise ValueError(f"{error_prefix}_READER_WINDOW_CHECKPOINT_INVALID")
            per_tile.add(scene_id)
            aggregate = expected_by_scene.setdefault(scene_id, {"windows": [], "selected_pixels": 0})
            aggregate["windows"].append({"tile_id": tile["tile_id"], "sha256": fingerprint})
            aggregate["selected_pixels"] += selected_pixels
    actual_sources = summary.get("sources")
    if not isinstance(actual_sources, list):
        raise ValueError(f"{error_prefix}_READER_WINDOW_SUMMARY_INVALID")
    actual_by_scene = {}
    for source in actual_sources:
        scene_id = source.get("scene_id") if isinstance(source, dict) else None
        if not isinstance(scene_id, str) or scene_id in actual_by_scene:
            raise ValueError(f"{error_prefix}_READER_WINDOW_SUMMARY_INVALID")
        actual_by_scene[scene_id] = source
    if set(actual_by_scene) != set(expected_by_scene):
        raise ValueError(f"{error_prefix}_READER_WINDOW_MISMATCH")
    for scene_id, expected in expected_by_scene.items():
        actual = actual_by_scene[scene_id]
        if (actual.get("reader_window_schema") != schema
                or actual.get("reader_windows") != expected["windows"]
                or actual.get("selected_pixels") != expected["selected_pixels"]):
            raise ValueError(f"{error_prefix}_READER_WINDOW_MISMATCH")


def load_month_result(path, month: str, *, verify_masks: bool = True) -> dict:
    """Verify month metadata and, by default, every raster.

    A single-tile renderer may skip the whole-month raster audit only when it
    independently verifies the requested raster against this bound manifest.
    Analysis and transfer callers retain the full verification default.
    """
    path = Path(path)
    plan = _load(path / "plan.json")
    if month not in plan["months"]:
        raise ValueError("ARCHIVE_JOB_MONTH_NOT_PLANNED")
    document = _load(path / "months" / month / "result.json")
    if (document.get("schema") != "open-archive-month-result/v1"
            or document.get("job_id") != path.name
            or document.get("month") != month
            or document.get("plan_sha256") != _sha(path / "plan.json")):
        raise ValueError("ARCHIVE_JOB_MONTH_RESULT_INVALID")
    summary = document.get("summary")
    if not isinstance(summary, dict) or summary.get("month") != month:
        raise ValueError("ARCHIVE_JOB_MONTH_RESULT_INVALID")
    if verify_masks:
        _verify_mask_entries(
            path, month, summary.get("target_mask_tiles") or [],
            {tile["tile_id"] for tile in plan["grid"]["tiles"]},
            error_prefix="ARCHIVE_JOB_MONTH_RESULT",
        )
        _verify_reader_window_entries(path, month, summary, plan, error_prefix="ARCHIVE_JOB_MONTH_RESULT")
    return summary


def _publish_verified_result(path: Path) -> dict:
    """Atomically expose a complete, checksum-verified local evidence result."""
    plan = _load(path / "plan.json")
    result = _load(path / "result.json")
    if (result.get("job_id") != path.name
            or result.get("geometry_sha256") != plan["grid"]["geometry_sha256"]
            or result.get("state") not in {"COMPLETE", "COMPLETED_WITH_GAPS"}):
        raise ValueError("ARCHIVE_JOB_PUBLICATION_RESULT_INVALID")
    expected_tile_ids = {tile["tile_id"] for tile in plan["grid"]["tiles"]}
    for month in result.get("monthly", []):
        _verify_mask_entries(
            path, str(month.get("month")), month.get("target_mask_tiles") or [],
            expected_tile_ids, error_prefix="ARCHIVE_JOB_PUBLICATION",
        )
        _verify_reader_window_entries(path, str(month.get("month")), month, plan,
                                      error_prefix="ARCHIVE_JOB_PUBLICATION")
    if [month.get("month") for month in result.get("monthly", [])] != plan["months"]:
        raise ValueError("ARCHIVE_JOB_PUBLICATION_MONTH_SET_INCOMPLETE")
    publication = {
        "schema": "open-archive-publication/v1",
        "publication_state": "PUBLISHED_LOCAL_EVIDENCE",
        "job_id": path.name,
        "result_state": result["state"],
        "result_sha256": _sha(path / "result.json"),
        "plan_sha256": _sha(path / "plan.json"),
        "month_count": len(result["monthly"]),
        "scientific_validation": result.get("scientific_validation", "COMPUTED_UNVALIDATED"),
        "published_at": datetime.now(timezone.utc).isoformat(),
    }
    _atomic_json(path / "publication.json", publication)
    return publication


def load_published_result(path, *, verify_masks: bool = False) -> dict:
    """Verify the publication pointer and optionally every raster before transfer."""
    path = Path(path)
    publication = _load(path / "publication.json")
    if (publication.get("schema") != "open-archive-publication/v1"
            or publication.get("publication_state") != "PUBLISHED_LOCAL_EVIDENCE"
            or publication.get("job_id") != path.name):
        raise ValueError("ARCHIVE_JOB_PUBLICATION_INVALID")
    if _sha(path / "plan.json") != publication.get("plan_sha256"):
        raise ValueError("ARCHIVE_JOB_PUBLICATION_PLAN_CHECKSUM_MISMATCH")
    if _sha(path / "result.json") != publication.get("result_sha256"):
        raise ValueError("ARCHIVE_JOB_PUBLICATION_RESULT_CHECKSUM_MISMATCH")
    result = _load(path / "result.json")
    if (result.get("state") != publication.get("result_state")
            or len(result.get("monthly", [])) != publication.get("month_count")):
        raise ValueError("ARCHIVE_JOB_PUBLICATION_RESULT_MISMATCH")
    if verify_masks:
        plan = _load(path / "plan.json")
        if [month.get("month") for month in result.get("monthly", [])] != plan["months"]:
            raise ValueError("ARCHIVE_JOB_PUBLICATION_MONTH_SET_INCOMPLETE")
        expected_tile_ids = {tile["tile_id"] for tile in plan["grid"]["tiles"]}
        for month in result["monthly"]:
            _verify_mask_entries(
                path, str(month.get("month")), month.get("target_mask_tiles") or [],
                expected_tile_ids, error_prefix="ARCHIVE_JOB_PUBLICATION",
            )
            _verify_reader_window_entries(path, str(month.get("month")), month, plan,
                                          error_prefix="ARCHIVE_JOB_PUBLICATION")
    return result


def publish_job(path) -> dict:
    path = Path(path)
    with job_lock(path):
        status = _load(path / "status.json")
        if status.get("state") not in {"COMPLETE", "COMPLETED_WITH_GAPS"}:
            raise ValueError("ARCHIVE_JOB_NOT_READY_FOR_PUBLICATION")
        return _publish_verified_result(path)


def run_job(path, *, archive=None, reader=read_scene_on_grid, max_tiles=10000,
            workers=1, resume_cancelled=False, retry_failed_scenes=False,
            priority_months=None):
    path = Path(path)
    if type(max_tiles) is not int or not 1 <= max_tiles <= 100000:
        raise ValueError("ARCHIVE_JOB_EXECUTION_BUDGET_INVALID")
    if type(workers) is not int or not 1 <= workers <= 16:
        raise ValueError("ARCHIVE_JOB_WORKER_COUNT_INVALID")
    if _OUTPUT_GUARD.get() is not None and workers != 1:
        raise ValueError('ARCHIVE_OUTPUT_BUDGET_REQUIRES_SERIAL_WORKER')
    with job_lock(path):
        plan = _load(path / "plan.json")
        if plan["grid"].get("method_version") != METHOD_VERSION:
            raise ValueError("ARCHIVE_JOB_METHOD_VERSION_OBSOLETE")
        if priority_months is None:
            policy_path = path.parent / "execution-policy.json"
            priority_months = _load(policy_path).get("priority_months", []) if policy_path.exists() else []
        if (not isinstance(priority_months, (list, tuple))
                or any(not isinstance(month, str) or month not in plan["months"]
                       for month in priority_months)):
            raise ValueError("ARCHIVE_JOB_PRIORITY_MONTH_INVALID")
        priorities = list(dict.fromkeys(priority_months))
        previous_status = _load(path / "status.json")
        deferred_months = {
            month for month in previous_status.get("deferred_months", [])
            if month in plan["months"]
        }
        if resume_cancelled and (path / "cancel.json").exists():
            (path / "cancel.json").unlink()
        if (path / "cancel.json").exists():
            _state(path, "CANCELLED")
            return job_status(path)
        owns_archive = archive is None
        archive = archive or OpenArchive(radiometry_root=path.parent / "references" / "radiometry")
        monthly, executed = [], 0
        # Keep retrying outage-affected months, but let the first pass reach
        # every unaffected month before returning to deferred work.
        month_order = ([month for month in plan["months"] if month not in deferred_months]
                       + [month for month in plan["months"] if month in deferred_months])
        # Scheduling only: immutable scope, period, method, and final ordered
        # monthly result remain unchanged. Priority does not imply acceptance.
        month_order = priorities + [month for month in month_order if month not in priorities]
        _state(path, "RUNNING", deferred_months=sorted(deferred_months))
        try:
            for month in month_order:
                folder = path / "months" / month
                folder.mkdir(parents=True, exist_ok=True)
                month_result_path = folder / "result.json"
                if month_result_path.exists():
                    try:
                        completed_month = load_month_result(path, month)
                    except (OSError, ValueError, KeyError):
                        pass
                    else:
                        if not retry_failed_scenes or not completed_month.get("failed_scenes"):
                            monthly.append(completed_month)
                            continue
                catalogue_path = folder / "catalogue.json"
                if catalogue_path.exists():
                    catalogue = _load(catalogue_path)
                    # Cached discovery is reusable; cached *effective*
                    # calibration is not. Derive it again from the immutable
                    # source snapshot under the current policy.
                    normalized = [normalize_open_scene(source["raw_metadata"],
                                                       radiometry_evidence=source.get("radiometry_evidence"))
                                  if source.get("raw_metadata") is not None else source
                                  for source in catalogue["scenes"]]
                    if normalized != catalogue["scenes"]:
                        catalogue = {**catalogue, "scenes": normalized}
                        _atomic_json(catalogue_path, catalogue)
                else:
                    year, number = map(int, month.split("-"))
                    start = max(plan["start"], month + "-01")
                    end = min(plan["end"], f"{month}-{calendar.monthrange(year, number)[1]:02d}")
                    catalogue = archive.discover(plan["grid"]["geometry"], start, end,
                                                collection=plan["collection"], page_size=min(50, plan["max_scenes_per_month"]),
                                                max_scenes=plan["max_scenes_per_month"])
                    _atomic_json(catalogue_path, catalogue)
                summaries, pending, repair_candidates = {}, [], {}
                repair_incomplete_month = not month_result_path.exists()
                for tile in plan["grid"]["tiles"]:
                    if (path / "cancel.json").exists():
                        _state(path, "CANCELLED")
                        return job_status(path)
                    summary = _checkpoint(path, month, tile,
                                          reader_window_schema=plan.get("reader_window_schema"))
                    should_repair = ((retry_failed_scenes or repair_incomplete_month)
                                     and summary is not None and summary.get("failed_scenes"))
                    if summary is None or should_repair:
                        pending.append(tile)
                        if summary is not None:
                            repair_candidates[tile["tile_id"]] = summary
                    else:
                        summaries[tile["tile_id"]] = summary

                remaining = max_tiles - executed
                if pending and remaining <= 0:
                    _state(path, "PAUSED_BUDGET")
                    return job_status(path)

                requested_batch = pending[:remaining]
                occupied = sum(p.stat().st_size for p in path.rglob("*") if p.is_file())
                projected = occupied
                batch = []
                for tile in requested_batch:
                    projected += tile["width"] * tile["height"] * 5 + 1_000_000
                    if projected > plan["max_output_bytes"]:
                        break
                    batch.append(tile)
                if pending and not batch:
                    _state(path, "PAUSED_DISK_BUDGET")
                    return job_status(path)

                def process_tile(tile):
                    try:
                        result = composite_tile(
                            tile, catalogue["scenes"], reader=reader,
                            threshold=plan["threshold"],
                            minimum_coverage=plan["minimum_coverage"],
                        )
                        existing = repair_candidates.get(tile["tile_id"])
                        if existing is not None and not _repair_improves_checkpoint(
                                existing, result["summary"]):
                            return tile["tile_id"], existing
                        _save_tile(folder, tile, result)
                        return tile["tile_id"], result["summary"]
                    finally:
                        # Close datasets while their owning worker is still
                        # alive, not during thread-local
                        # destruction when a monthly executor shuts down.
                        # No array, grid, scene ranking or threshold is changed.
                        _clear_source_cache()

                if len(batch) == 1 or workers == 1:
                    completed = map(process_tile, batch)
                    for tile_id, tile_summary in completed:
                        summaries[tile_id] = tile_summary
                        executed += 1
                elif batch:
                    with ThreadPoolExecutor(max_workers=min(workers, len(batch)),
                                            thread_name_prefix="open-water-tile") as pool:
                        for tile_id, tile_summary in pool.map(process_tile, batch):
                            summaries[tile_id] = tile_summary
                            executed += 1

                if (path / "cancel.json").exists():
                    _state(path, "CANCELLED")
                    return job_status(path)
                if len(batch) < len(pending):
                    state = "PAUSED_BUDGET" if len(requested_batch) < len(pending) else "PAUSED_DISK_BUDGET"
                    _state(path, state)
                    return job_status(path)
                summary = summarize_full_extent(plan["grid"], summaries, minimum_coverage=plan["minimum_coverage"])
                if _has_mass_transient_scene_outage(summary):
                    deferred_months.add(month)
                    _state(path, "RUNNING", current_month=month,
                           deferred_months=sorted(deferred_months),
                           last_error="ARCHIVE_MONTH_TRANSIENT_SCENE_OUTAGE")
                    continue
                classifications = {
                    tile["tile_id"]: _load_classification(folder, tile)
                    for tile in plan["grid"]["tiles"]
                }
                if plan["target_association"] == "CONNECTED_TO_REFERENCE_SEED":
                    association = associate_target_water([
                        {"tile": tile, "classification": classifications[tile["tile_id"]]}
                        for tile in plan["grid"]["tiles"]
                    ], plan["reference_seed"]["geometry"])
                    masks = association.pop("masks")
                else:
                    masks = {tile_id: values == 2 for tile_id, values in classifications.items()}
                    candidate = summary["water_area_km2"]
                    association = {
                        "state": "NO_DATA" if candidate is None else "COMPLETE",
                        "association_method": "ALL_CLASSIFIED_WATER_WITHIN_AOI",
                        "target_water_area_km2": candidate,
                        "candidate_water_area_km2": candidate,
                        "excluded_disconnected_water_area_km2": 0.0 if candidate is not None else None,
                        "selected_pixel_count": summary["water_pixels"],
                        "candidate_water_pixel_count": summary["water_pixels"],
                    }
                target_masks = [
                    _save_target_mask(path, folder, tile, masks[tile["tile_id"]],
                                      classifications[tile["tile_id"]])
                    for tile in plan["grid"]["tiles"]
                ]
                target_area = association["target_water_area_km2"] if summary["water_area_km2"] is not None else None
                association["target_water_area_km2"] = target_area
                summary.update(
                    target_association=plan["target_association"],
                    target_association_state=association.pop("state"),
                    target_mask_tiles=target_masks,
                    candidate_water_area_km2=association.pop("candidate_water_area_km2"),
                    excluded_disconnected_water_area_km2=association.pop("excluded_disconnected_water_area_km2"),
                    association_method=association.pop("association_method"),
                    association_selected_pixels=association.pop("selected_pixel_count"),
                    association_candidate_pixels=association.pop("candidate_water_pixel_count"),
                    sensitivity_scope="ALL_CLASSIFIED_WATER_WITHIN_SEARCH_AOI_NOT_TARGET_ASSOCIATED",
                    water_area_km2=target_area,
                    water_area_lower_km2=target_area if target_area is not None else 0.0,
                    water_area_upper_km2=(target_area + summary["unknown_area_km2"]
                                          if target_area is not None else summary["unknown_area_km2"]),
                )
                incomplete = catalogue["state"] != "COMPLETE" or bool(catalogue.get("rejected"))
                if not catalogue.get("scenes"):
                    summary["state"] = "UNAVAILABLE"
                    summary["unavailable_reason"] = "NO_ARCHIVE_SCENES_FOR_MONTH"
                elif incomplete and summary["state"] == "COMPLETE":
                    summary["state"] = "PARTIAL_CATALOGUE"
                summary.update(month=month, catalogue_state=catalogue["state"],
                               rejected_scene_count=len(catalogue.get("rejected", [])),
                               observed_acquisition_days=sorted({s["acquisition_datetime"][:10]
                                   for item in summaries.values() for s in item["sources"]}))
                summary["publication_state"] = "COMPLETE_MONTH_LOCAL_EVIDENCE"
                _atomic_json(month_result_path, {
                    "schema": "open-archive-month-result/v1",
                    "job_id": path.name,
                    "month": month,
                    "plan_sha256": _sha(path / "plan.json"),
                    "summary": summary,
                })
                deferred_months.discard(month)
                monthly.append(summary)
            if deferred_months:
                raise RuntimeError("ARCHIVE_MONTH_TRANSIENT_SCENE_OUTAGE")
            month_order_index = {month: index for index, month in enumerate(plan["months"])}
            monthly.sort(key=lambda item: month_order_index[item["month"]])
            state = "COMPLETE" if all(m["state"] == "COMPLETE" for m in monthly) else "COMPLETED_WITH_GAPS"
            _atomic_json(path / "result.json", {"state": state, "monthly": monthly,
                "job_id": path.name, "geometry_sha256": plan["grid"]["geometry_sha256"],
                "provenance": plan["provenance"], "method_version": plan["grid"]["method_version"],
                "scientific_validation": "COMPUTED_UNVALIDATED",
                "temporal_semantics": "TIME_WINDOW_COMPOSITE_NOT_SINGLE_DATE",
                "publication_state": "LOCAL_EVIDENCE_ONLY_NOT_PUBLISHED_TO_DWH"})
            _publish_verified_result(path)
            _state(path, state, deferred_months=[])
            return job_status(path)
        except Exception as exc:
            _state(path, "FAILED_RESUMABLE", error_type=type(exc).__name__,
                   deferred_months=sorted(deferred_months))
            raise
        finally:
            if owns_archive:
                archive.close()


def run_job_resilient(path, *, outage_retries=0, outage_backoff_seconds=60, **kwargs):
    """Restart a resumable job after provider-wide scene outages.

    A new ``run_job`` invocation creates a fresh Rasterio/GDAL client state
    while verified checkpoints remain on disk. Other errors are never hidden.
    """
    if (type(outage_retries) is not int or not 0 <= outage_retries <= 100
            or isinstance(outage_backoff_seconds, bool)
            or not isinstance(outage_backoff_seconds, (int, float))
            or not 1 <= outage_backoff_seconds <= 600):
        raise ValueError("ARCHIVE_JOB_OUTAGE_RETRY_POLICY_INVALID")
    for attempt in range(outage_retries + 1):
        try:
            return run_job(path, **kwargs)
        except RuntimeError as exc:
            if str(exc) != "ARCHIVE_MONTH_TRANSIENT_SCENE_OUTAGE" or attempt >= outage_retries:
                raise
            time.sleep(min(300.0, float(outage_backoff_seconds) * (2 ** attempt)))
    raise AssertionError("unreachable")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    plan = commands.add_parser("plan", help="offline plan only; no downloads")
    aoi_source = plan.add_mutually_exclusive_group(required=True)
    aoi_source.add_argument("--aoi", type=Path, help="Legacy GeoJSON Feature with properties.source and properties.scope")
    aoi_source.add_argument("--registry-component", help="Exact component_id from the versioned AOI registry")
    plan.add_argument("--registry-root", type=Path, default=None)
    plan.add_argument("--start", required=True)
    plan.add_argument("--end", required=True)
    plan.add_argument("--root", type=Path, default=Path("AI-For-Energy-parser/storage/eo/full_extent"))
    plan.add_argument("--resolution", type=int, default=30)
    plan.add_argument("--tile-pixels", type=int, default=600)
    plan.add_argument("--max-output-gb", type=float, default=8.)
    for name in ("run", "status", "cancel", "publish"):
        command = commands.add_parser(name)
        command.add_argument("job", type=Path)
        if name == "run":
            command.add_argument("--max-tiles", type=int, default=10)
            command.add_argument("--workers", type=int, default=1)
            command.add_argument("--resume-cancelled", action="store_true")
            command.add_argument("--retry-failed-scenes", action="store_true")
            command.add_argument("--priority-month", action="append", default=None,
                                 help="process this planned month first; repeatable, no months are omitted")
            command.add_argument("--outage-retries", type=int, default=0)
            command.add_argument("--outage-backoff-seconds", type=float, default=60)
    args = parser.parse_args()
    if args.command == "plan":
        parameters = dict(
            start=args.start, end=args.end, resolution_m=args.resolution,
            tile_pixels=args.tile_pixels,
            max_output_bytes=int(args.max_output_gb * 1_000_000_000),
        )
        if args.registry_component:
            registry = load_registry(args.registry_root) if args.registry_root else load_registry()
            component = select_component(registry, component_id=args.registry_component)
            path = create_job_from_component(args.root, component=component, registry=registry, **parameters)
        else:
            aoi = json.loads(args.aoi.read_text(encoding="utf-8"))
            path = create_job(args.root, geometry=aoi["geometry"], provenance=aoi["properties"],
                              **parameters)
        print(json.dumps({"job_path": str(path), **job_status(path)}, ensure_ascii=False))
    elif args.command == "run":
        print(json.dumps(run_job_resilient(
            args.job, max_tiles=args.max_tiles, workers=args.workers,
            resume_cancelled=args.resume_cancelled,
            retry_failed_scenes=args.retry_failed_scenes,
            priority_months=args.priority_month,
            outage_retries=args.outage_retries,
            outage_backoff_seconds=args.outage_backoff_seconds,
        ), ensure_ascii=False))
    elif args.command == "cancel":
        cancel_job(args.job)
        print(json.dumps({"cancellation_requested": True}))
    elif args.command == "publish":
        print(json.dumps(publish_job(args.job), ensure_ascii=False))
    else:
        print(json.dumps(job_status(args.job), ensure_ascii=False))


if __name__ == "__main__":
    main()
