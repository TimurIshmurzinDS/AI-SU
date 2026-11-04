"""Read-only analysis projection for completed full-extent archive jobs."""
from __future__ import annotations

import hashlib
import io
import json
import math
import re
from calendar import monthrange
from datetime import date
from functools import lru_cache
from pathlib import Path
from statistics import mean, median

from pyproj import Transformer

from . import archive_jobs
from .descriptive import descriptive_diagnostics
from .trend import seasonal_trend_diagnostics
from .measurement_support import measurement_support

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_JOB_ROOT = ROOT / "AI-For-Energy-parser" / "storage" / "eo" / "full_extent"
BALKHASH_ENTITY_ID = "ent_574a2e7e7c6d589ea0162d407a844559"
ILI_ENTITY_ID = "ent_b4e4255bf6645527b05a0e2871dc4520"
ENTITY_SCOPES = {
    BALKHASH_ENTITY_ID: {"BALKHASH_LAKE"},
    ILI_ENTITY_ID: {"ILI_KAZAKHSTAN_RIVER", "ILI_DELTA"},
}
ENTITY_LABELS = {BALKHASH_ENTITY_ID: "Балхаш", ILI_ENTITY_ID: "Или и дельта"}
JOB_ID = re.compile(r"open-s2-[0-9a-f]{24}\Z")
MONTH_ID = re.compile(r"20\d{2}-(?:0[1-9]|1[0-2])\Z")
TILE_ID = re.compile(r"tile-[0-9a-f]{20}\Z")


def _months(first: date, last: date) -> list[str]:
    values, cursor = [], first.replace(day=1)
    while cursor <= last:
        values.append(cursor.strftime("%Y-%m"))
        cursor = date(cursor.year + (cursor.month == 12), cursor.month % 12 + 1, 1)
    return values


def _change(first: float, last: float) -> dict:
    return {
        "change_km2": round(last - first, 6),
        "change_percent": round((last - first) / first * 100, 3) if first else None,
    }


def _month_quality(source: dict | None) -> tuple[str, list[str]]:
    if source is None:
        return "NO_DATA", []
    flags = list(dict.fromkeys(source.get("quality_flags") or []))
    for flag, field in (
        ("CLOUD_LIMITED", "cloud_unresolved_area_km2"),
        ("ICE_LIMITED", "ice_unresolved_area_km2"),
    ):
        if float(source.get(field) or 0) > 0 and flag not in flags:
            flags.append(flag)
    if source.get("failed_scenes") and "SOURCE_READ_FAILURES" not in flags:
        flags.append("SOURCE_READ_FAILURES")
    state = str(source.get("state") or "NO_DATA")
    if state == "NO_DATA" and "ICE_LIMITED" in flags:
        state = "ICE_LIMITED"
    return state, flags


def _validated_period(entity_id: str, start: str, end: str, *, national=False) -> tuple[date, date]:
    if entity_id not in ENTITY_SCOPES and not national:
        raise ValueError("FULL_EXTENT_ENTITY_NOT_SUPPORTED")
    if not re.fullmatch(r'ent_[A-Za-z0-9_-]{1,180}',entity_id):
        raise ValueError('INVALID_CANONICAL_ENTITY_ID')
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    if last < first or (last - first).days > 366 * 5:
        raise ValueError("AREA_ANALYSIS_WINDOW_MUST_BE_ORDERED_AND_AT_MOST_FIVE_YEARS")
    return first, last


def _job_paths(root: Path) -> list[Path]:
    if not root.exists():
        return []
    return [path for path in sorted(root.iterdir()) if path.is_dir() and JOB_ID.fullmatch(path.name)]


def _overview(path: Path, plan: dict | None = None, *, month_loader=None) -> dict:
    plan = plan or archive_jobs._load(path / "plan.json")
    month_loader = month_loader or archive_jobs.load_month_result
    status = archive_jobs.job_status(path)
    completed_months = 0
    if not (path / "publication.json").exists():
        for month in plan["months"]:
            if (path / "months" / month / "result.json").exists():
                try:
                    month_loader(path, month)
                except (OSError, ValueError):
                    continue
                completed_months += 1
        publication_state = "PARTIAL_MONTHS_VERIFIED" if completed_months else "NOT_PUBLISHED"
    else:
        try:
            archive_jobs.load_published_result(path)
        except (OSError, ValueError):
            publication_state = "INTEGRITY_FAILED"
        else:
            publication_state = "VERIFIED_LOCAL_EVIDENCE"
            completed_months = len(plan["months"])
    return {
        "job_id": path.name,
        "state": status["state"],
        "component_id": plan["provenance"].get("component_id"),
        "object_scope": plan["provenance"].get("scope"),
        "start": plan["start"], "end": plan["end"],
        "completed_tile_tasks": status["completed_tile_tasks"],
        "total_tile_tasks": status["total_tile_tasks"],
        "estimated_output_bytes": status["estimated_output_bytes"],
        "scientific_validation": status["scientific_validation"],
        "publication_state": publication_state,
        "completed_months": completed_months,
        "total_months": len(plan["months"]),
    }


def list_job_overviews(root: Path = DEFAULT_JOB_ROOT) -> list[dict]:
    return [_overview(path) for path in _job_paths(Path(root))]


def _display_grid(tile: dict) -> dict:
    """Use the complete raster footprint, warped to Leaflet's Web Mercator."""
    from rasterio.transform import from_bounds

    bounds = Transformer.from_crs(tile["crs"], "EPSG:3857", always_xy=True).transform_bounds(
        *tile["bounds_projected"],
    )
    west, south, east, north = Transformer.from_crs(
        "EPSG:3857", "EPSG:4326", always_xy=True,
    ).transform_bounds(*bounds)
    return {
        "bounds": [[south, west], [north, east]],
        "transform": from_bounds(*bounds, width=tile["width"], height=tile["height"]),
        "crs": "EPSG:3857", "width": tile["width"], "height": tile["height"],
    }


def render_target_mask_png(job_id: str, month: str, tile_id: str, *,
                           root: Path = DEFAULT_JOB_ROOT, palette: str = "cyan",
                           expected_sha256: str | None = None) -> bytes:
    """Render a checksum-verified target mask tile as transparent PNG."""
    if (not JOB_ID.fullmatch(job_id) or not MONTH_ID.fullmatch(month)
            or not TILE_ID.fullmatch(tile_id) or palette not in {"cyan", "orange"}
            or (expected_sha256 is not None and not re.fullmatch(r"[0-9a-f]{64}", expected_sha256))):
        raise ValueError("FULL_EXTENT_MASK_ID_INVALID")
    root, job_path = Path(root).resolve(), (Path(root) / job_id).resolve()
    if job_path.parent != root:
        raise ValueError("FULL_EXTENT_MASK_ID_INVALID")
    if (job_path / "publication.json").exists():
        result = archive_jobs.load_published_result(job_path)
    else:
        result = {"monthly": [archive_jobs.load_month_result(job_path, month, verify_masks=False)]}
    rows = [row for row in result.get("monthly", []) if row.get("month") == month]
    if len(rows) != 1:
        raise ValueError("FULL_EXTENT_MASK_NOT_FOUND")
    entries = [item for item in rows[0].get("target_mask_tiles", []) if item.get("tile_id") == tile_id]
    if len(entries) != 1:
        raise ValueError("FULL_EXTENT_MASK_NOT_FOUND")
    entry = entries[0]
    if expected_sha256 is not None and expected_sha256 != entry.get("sha256"):
        # A valid new publication can have the same plan/job ID but new pixels.
        # Never substitute it for evidence referenced by an older saved report.
        raise ValueError("FULL_EXTENT_MASK_REVISION_MISMATCH")
    expected = f"months/{month}/{tile_id}.target.tif"
    if entry.get("relative_path") != expected:
        raise ValueError("FULL_EXTENT_MASK_PATH_MISMATCH")
    target = (job_path / expected).resolve()
    if target.parent != (job_path / "months" / month).resolve():
        raise ValueError("FULL_EXTENT_MASK_CHECKSUM_MISMATCH")
    # Verify and render one immutable byte snapshot. Hashing the path and later
    # reopening it races the publisher's atomic replacement of that same path.
    snapshot = target.read_bytes()
    if hashlib.sha256(snapshot).hexdigest() != entry.get("sha256"):
        raise ValueError("FULL_EXTENT_MASK_CHECKSUM_MISMATCH")
    import numpy as np
    from rasterio.io import MemoryFile
    from affine import Affine
    from rasterio.warp import reproject, Resampling
    from PIL import Image
    plan = archive_jobs._load(job_path / "plan.json")
    tile = next((item for item in plan["grid"]["tiles"] if item["tile_id"] == tile_id), None)
    if tile is None:
        raise ValueError("FULL_EXTENT_MASK_NOT_FOUND")
    display = _display_grid(tile)
    with MemoryFile(snapshot) as memory, memory.open() as raster:
        source = raster.read(1)
        if (raster.width != tile["width"] or raster.height != tile["height"]
                or str(raster.crs) != tile["crs"]
                or not raster.transform.almost_equals(Affine(*tile["transform"]))):
            raise ValueError("FULL_EXTENT_MASK_GRID_MISMATCH")
        if not set(np.unique(source)).issubset({0, 1, 255}):
            raise ValueError("FULL_EXTENT_MASK_VALUES_INVALID")
        values = np.full((display["height"], display["width"]), 255, dtype="uint8")
        reproject(source=source, destination=values, src_transform=raster.transform,
                  src_crs=raster.crs, src_nodata=255, dst_transform=display["transform"],
                  dst_crs=display["crs"], dst_nodata=255, resampling=Resampling.nearest)
    color = (0, 166, 206, 210) if palette == "cyan" else (236, 139, 35, 210)
    rgba = np.zeros((*values.shape, 4), dtype="uint8")
    rgba[values == 1] = color
    output = io.BytesIO()
    Image.fromarray(rgba, mode="RGBA").save(output, format="PNG", optimize=True)
    return output.getvalue()


def _annual(monthly: list[dict]) -> list[dict]:
    result = []
    years = sorted({row["month"][:4] for row in monthly})
    for year in years:
        rows = [row for row in monthly if row["month"].startswith(year) and row["area_km2"] is not None]
        expected = sum(row["month"].startswith(year) for row in monthly)
        values = [float(row["area_km2"]) for row in rows]
        result.append({
            "year": int(year), "observed_months": len(values), "expected_months": expected,
            "mean_km2": round(mean(values), 6) if values else None,
            "median_km2": round(median(values), 6) if values else None,
            "min_km2": min(values) if values else None,
            "max_km2": max(values) if values else None,
        })
    return result


def _series(path: Path, plan: dict, result: dict, requested_months: list[str],
            requested_first: date, requested_last: date) -> dict:
    tile_bounds = {}
    for tile in plan["grid"]["tiles"]:
        tile_bounds[tile["tile_id"]] = _display_grid(tile)["bounds"]
    by_month = {row["month"]: row for row in result.get("monthly", [])}
    monthly, observations = [], []
    for month in requested_months:
        year, number = map(int, month.split("-"))
        calendar_start = date(year, number, 1)
        calendar_end = date(year, number, monthrange(year, number)[1])
        composite_start = max(calendar_start, date.fromisoformat(plan["start"]))
        composite_end = min(calendar_end, date.fromisoformat(plan["end"]))
        full_calendar_month = composite_start == calendar_start and composite_end == calendar_end
        source = by_month.get(month)
        quality_state, quality_flags = _month_quality(source)
        support = measurement_support(source or {})
        calendar_eligible = (full_calendar_month and requested_first <= calendar_start
                             and requested_last >= calendar_end)
        comparative_eligible = calendar_eligible and quality_state == "COMPLETE"
        value = source.get("water_area_km2") if source else None
        if support['state'] == 'INCONSISTENT_EVIDENCE':
            quality_state, comparative_eligible, value = 'INTEGRITY_FAILED', False, None
            quality_flags = [*quality_flags,'MEASUREMENT_SUPPORT_INCONSISTENT']
        product_id = "archive-" + hashlib.sha256(f"{path.name}|{month}".encode()).hexdigest()[:20]
        monthly.append({
            "month": month, "area_km2": value,
            "area_lower_km2": source.get("water_area_lower_km2") if source and support['state'] != 'INCONSISTENT_EVIDENCE' else None,
            "area_upper_km2": source.get("water_area_upper_km2") if source and support['state'] != 'INCONSISTENT_EVIDENCE' else None,
            "observed_days": len(source.get("observed_acquisition_days", [])) if source else 0,
            "sample_count": len(source.get("sources", [])) if source else 0,
            "product_ids": [product_id] if value is not None else [],
            "quality_state": quality_state,
            "quality_flags": quality_flags,
            "unavailable_reason": source.get("unavailable_reason") if source else None,
            "window_start": composite_start.isoformat(),
            "window_end": composite_end.isoformat(),
            "full_calendar_month": full_calendar_month,
            "calendar_eligible": calendar_eligible,
            "comparative_eligible": comparative_eligible,
            "measurement_support": support,
        })
        if value is None:
            continue
        dates = source.get("observed_acquisition_days") or []
        observed = dates[0] if dates else month + "-01"
        mask_tiles = [{
            "tile_id": item["tile_id"],
            "bounds": tile_bounds[item["tile_id"]],
            "display_crs": "EPSG:3857",
            "url": (f"/api/eo/full-extent/jobs/{path.name}/months/{month}/tiles/"
                    f"{item['tile_id']}.png?sha256={item['sha256']}"),
            "sha256": item["sha256"],
        } for item in source.get("target_mask_tiles", []) if item.get("tile_id") in tile_bounds]
        observations.append({
            "product_id": product_id, "date": observed,
            "acquisition_datetime": observed + "T00:00:00Z",
            "area_km2": value,
            "area_lower_km2": source.get("water_area_lower_km2"),
            "area_upper_km2": source.get("water_area_upper_km2"),
            "artifact_id": None,
            "scene_id": f"monthly-composite:{len(source.get('sources', []))}-scenes",
            "valid_pixel_fraction": source.get("valid_pixel_fraction"),
            # Usable pixels and geometric scene coverage are different measures.
            # The archive does not currently publish an independent swath union.
            "scene_coverage_fraction": source.get("scene_coverage_fraction"),
            "measurement_support": support,
            "scientific_validation": result.get("scientific_validation", "COMPUTED_UNVALIDATED"),
            "mask_tiles": mask_tiles,
            "quality_state": quality_state,
            "unknown_area_km2": source.get("unknown_area_km2"),
            "observed_acquisition_days": dates,
            "window_start": composite_start.isoformat(),
            "window_end": composite_end.isoformat(),
            "full_calendar_month": full_calendar_month,
            "comparative_eligible": comparative_eligible,
            "provenance": {
                "provider": plan.get("provider"), "collection": plan.get("collection"),
                "source_url": "https://earth-search.aws.element84.com/v1",
                "job_id": path.name, "component_id": plan["provenance"].get("component_id"),
                "geometry_sha256": plan["grid"]["geometry_sha256"],
            },
        })
    observed_months = [row for row in monthly if row["area_km2"] is not None]
    comparative_rows = [row for row in observed_months if row["comparative_eligible"]]
    values = [float(row["area_km2"]) for row in comparative_rows]
    acquisition_days = sorted({day for row in observations for day in row["observed_acquisition_days"]})
    summary = {
        "observation_count": len(observations), "observed_months": len(observed_months),
        "expected_months": len(requested_months),
        "missing_months": [row["month"] for row in monthly if row["area_km2"] is None],
        "first_observed_date": acquisition_days[0] if acquisition_days else None,
        "last_observed_date": acquisition_days[-1] if acquisition_days else None,
        "comparative_observed_months": len(comparative_rows),
        "comparison_start_month": comparative_rows[0]["month"] if comparative_rows else None,
        "comparison_end_month": comparative_rows[-1]["month"] if comparative_rows else None,
        "comparison_policy": "FULL_CALENDAR_MONTH_AND_COMPLETE_QUALITY",
        "min_km2": min(values) if values else None, "max_km2": max(values) if values else None,
        "change_km2": None, "change_percent": None,
        "endpoint_comparison_is_not_trend": True,
    }
    if len(values) > 1:
        summary.update(_change(values[0], values[-1]))
    comparable_months = [
        row if row["comparative_eligible"] else {
            **row, "area_km2": None, "area_lower_km2": None, "area_upper_km2": None,
            "product_ids": [],
        }
        for row in monthly
    ]
    comparable_observations = [row for row in observations if row["comparative_eligible"]]
    by_key = {row["month"]: row for row in observed_months if row["comparative_eligible"]}
    seasonal = []
    for row in observed_months:
        if not row["comparative_eligible"]:
            continue
        previous = f"{int(row['month'][:4]) - 1}{row['month'][4:]}"
        if previous in by_key:
            seasonal.append({"from": previous, "to": row["month"],
                             **_change(float(by_key[previous]["area_km2"]), float(row["area_km2"]))})
    parameters = {key: plan.get(key) for key in ("threshold", "minimum_coverage", "target_association")}
    return {
        "series_id": hashlib.sha256(f"{path.name}|{plan['grid']['geometry_sha256']}".encode()).hexdigest()[:16],
        "aoi_spatial_id": plan["provenance"].get("component_id") or path.name,
        "aoi_checksum": plan["grid"]["geometry_sha256"],
        "method_version": result.get("method_version") or plan["grid"]["method_version"],
        "parameters_hash": hashlib.sha256(json.dumps(parameters, sort_keys=True).encode()).hexdigest(),
        "metric": plan["provenance"].get("analysis_policy", {}).get("reported_metric", "surface_water_area"),
        "scope": "FULL_REQUESTED_AOI", "object_scope": plan["provenance"].get("scope"),
        "geometry_role": plan["provenance"].get("geometry_role"),
        "complete_reference_geometry": plan["provenance"].get("complete_reference_geometry") is True,
        "monthly": monthly, "observations": observations, "summary": summary,
        "seasonal_comparisons": seasonal, "annual_summaries": _annual(comparable_months),
        "descriptive_diagnostics": descriptive_diagnostics(comparable_months, comparable_observations),
        "trend_diagnostics": seasonal_trend_diagnostics(comparable_months),
        "limitations": [*(plan["provenance"].get("limitations") or []),
                        "COMPARATIVE_STATISTICS_REQUIRE_FULL_CALENDAR_MONTH_AND_COMPLETE_QUALITY"],
        "job_id": path.name,
    }


def analyze_archive_surface_area(entity_id: str, start: str, end: str, *,
                                 root: Path = DEFAULT_JOB_ROOT, registry: dict | None = None) -> dict:
    first, last = _validated_period(entity_id, start, end,national=registry is not None)
    requested_months = _months(first, last)
    national_record, national_components, national_warnings = None, {}, []
    if entity_id not in ENTITY_SCOPES:
        from .national_campaign import _validated_registry
        validated = _validated_registry(registry)
        national_record = next((row for row in validated['records'] if row['entity_id'] == entity_id),None)
        scopes = set()
        if national_record is None:
            national_warnings.append('NATIONAL_ENTITY_NOT_REGISTERED')
        elif national_record['resolution_suitability']['status'] != 'SUPPORTED_WITH_LIMITATIONS':
            national_warnings.append('INSUFFICIENT_SPATIAL_RESOLUTION'
                if national_record['resolution_suitability']['status'] == 'INSUFFICIENT_SPATIAL_RESOLUTION'
                else 'RESOLUTION_SUITABILITY_UNASSESSED')
        else:
            national_components = {c['component_id']:c for c in national_record['components']
                                   if c['geometry_role'] in {'SEARCH_ENVELOPE','ANALYTICAL_BOUNDARY'}}
            scopes = {c['object_scope'] for c in national_components.values()}
    else:
        scopes = ENTITY_SCOPES[entity_id]
    selected, obsolete = [], []
    for path in _job_paths(Path(root)):
        plan = archive_jobs._load(path / "plan.json")
        if plan["provenance"].get("scope") not in scopes:
            continue
        if entity_id not in ENTITY_SCOPES:
            provenance = plan['provenance']
            component = national_components.get(provenance.get('component_id'))
            if (component is None or provenance.get('canonical_entity_id') != entity_id
                    or provenance.get('registry_sha256') != registry['payload_sha256']
                    or provenance.get('geometry_sha256') != component['geometry_sha256']
                    or plan['grid']['geometry_sha256'] != component['geometry_sha256']
                    or provenance.get('country_boundary_sha256') != registry['country_boundary']['geometry_sha256']):
                continue
        if date.fromisoformat(plan["end"]) < first or date.fromisoformat(plan["start"]) > last:
            continue
        if plan["grid"].get("method_version") != archive_jobs.METHOD_VERSION:
            obsolete.append(path.name)
            continue
        selected.append((path, plan))
    # Private to this invocation: overview and numerical series consume the
    # same fully verified monthly snapshot. Never reuse it across requests.
    @lru_cache(maxsize=None)
    def verified_month(path: Path, month: str) -> dict:
        return archive_jobs.load_month_result(path, month)

    overviews = [_overview(path, plan, month_loader=verified_month) for path, plan in selected]
    series, publication_errors = [], []
    for path, plan in selected:
        result_path = path / "result.json"
        if result_path.exists():
            try:
                published = archive_jobs.load_published_result(path)
            except (OSError, ValueError):
                publication_errors.append(path.name)
            else:
                series.append(_series(path, plan, published, requested_months, first, last))
        else:
            month_rows = []
            for month in plan["months"]:
                if not (path / "months" / month / "result.json").exists():
                    continue
                try:
                    month_rows.append(verified_month(path, month))
                except (OSError, ValueError):
                    publication_errors.append(f"{path.name}:{month}")
            if month_rows:
                series.append(_series(path, plan, {
                    "state": "PARTIAL",
                    "monthly": month_rows,
                    "job_id": path.name,
                    "geometry_sha256": plan["grid"]["geometry_sha256"],
                    "method_version": plan["grid"]["method_version"],
                    "scientific_validation": "COMPUTED_UNVALIDATED",
                }, requested_months, first, last))
    complete_scopes = {
        item["object_scope"] for item in series
        if not item["summary"]["missing_months"]
        and all(row.get("quality_state") == "COMPLETE" for row in item["monthly"])
    }
    warnings = ["SCIENTIFIC_VALIDATION_INCOMPLETE", "NO_CAUSAL_ATTRIBUTION", "SURFACE_AREA_NOT_VOLUME",*national_warnings]
    if any(row.get('measurement_support',{}).get('state') == 'INCONSISTENT_EVIDENCE'
           for item in series for row in item['monthly']):
        warnings.append('MEASUREMENT_SUPPORT_INCONSISTENT')
    if obsolete:
        warnings.append("OBSOLETE_RADIOMETRY_PRODUCTS_EXCLUDED")
    if any(item.get("limitations") for item in series):
        warnings.append("ANALYTICAL_AOI_LIMITATIONS_APPLY")
    if any(
        row.get("area_km2") is not None and row.get("quality_state") != "COMPLETE"
        for item in series for row in item["monthly"]
    ):
        warnings.append("MONTH_QUALITY_GAPS")
    if any(
        row.get("quality_state") == "ICE_LIMITED" or "ICE_LIMITED" in (row.get("quality_flags") or [])
        for item in series for row in item["monthly"]
    ):
        warnings.append("ICE_LIMITED_MONTHS")
    if any(
        row.get("quality_state") == "UNAVAILABLE"
        for item in series for row in item["monthly"]
    ):
        warnings.append("UNAVAILABLE_MONTHS")
    if any(
        row.get("area_km2") is not None and not row.get("calendar_eligible", True)
        for item in series for row in item["monthly"]
    ):
        warnings.append("PARTIAL_CALENDAR_MONTHS_EXCLUDED_FROM_COMPARATIVE_STATISTICS")
    unfinished = [item for item in overviews if item["state"] not in {"COMPLETE", "COMPLETED_WITH_GAPS"}]
    if unfinished:
        warnings.append("FULL_EXTENT_PROCESSING_INCOMPLETE")
    if publication_errors:
        warnings.append("PUBLISHED_RESULT_INTEGRITY_FAILED")
    if 'MEASUREMENT_SUPPORT_INCONSISTENT' in warnings:
        state = 'INTEGRITY_FAILED'
    elif not series:
        state = "INTEGRITY_FAILED" if publication_errors else "PROCESSING" if overviews else "NO_DATA"
    elif (complete_scopes == scopes and not unfinished
          and (entity_id in ENTITY_SCOPES or {
              item['aoi_spatial_id'] for item in series
              if not item['summary']['missing_months']
              and all(row.get('quality_state') == 'COMPLETE' for row in item['monthly'])
          } == set(national_components))):
        state = "COMPLETE"
    else:
        state = "PARTIAL"
    result = {
        "schema_version": 2, "kind": "surface_area_analysis", "source_kind": "FULL_EXTENT_ARCHIVE_JOB",
        "entity_id": entity_id, "entity_iri": "https://aiforenergy.kz/id/entity/" + entity_id,
        "label": ENTITY_LABELS.get(entity_id) or (national_record or {}).get('label') or entity_id,
        "start": start, "end": end, "state": state,
        "series": sorted(series, key=lambda item: (item["object_scope"], item["series_id"])),
        "jobs": overviews, "warnings": sorted(set(warnings)), "read_only": True,
        "publication_errors": publication_errors,
        "processing_jobs_started": 0,
        "methodology": ("Monthly fixed-grid Sentinel-2 L2A composites over independently versioned full analytical AOIs. "
                        "Cloud, ice and nodata remain unknown; lower/upper bounds are not statistical confidence intervals. "
                        "No gap filling or causal attribution."),
    }
    if entity_id not in ENTITY_SCOPES:
        result['resolution_suitability'] = (national_record or {}).get('resolution_suitability') or {'status':'UNASSESSED'}
    result["analysis_id"] = hashlib.sha256(json.dumps(result, sort_keys=True, default=str).encode()).hexdigest()[:24]
    return result
