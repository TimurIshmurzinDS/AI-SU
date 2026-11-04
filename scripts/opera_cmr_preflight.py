"""Bounded, metadata-only NASA CMR preflight for versioned AI-SU water AOIs.

The script never downloads granule assets. CMR spatial search uses the AOI
bounds as a candidate filter; product footprints are intersected locally when
present, while bbox-only records remain explicitly conservative candidates.
"""
from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta, timezone
import json
import math
from pathlib import Path
import re
import sys
from typing import Any

import requests
from shapely.geometry import box, shape


CMR_URL = "https://cmr.earthdata.nasa.gov/search/granules.json"
COLLECTIONS = {
    "DSWX_HLS_V1": "C2617126679-POCLOUD",
    "DSWX_S1_V1": "C2949811996-POCLOUD",
}
MAX_PAGE_SIZE = 200
MAX_PAGES = 20
MAX_RESULTS = 4_000
MAX_RESPONSE_BYTES = 8_000_000
MAX_TOTAL_RESPONSE_BYTES = 100_000_000
MAX_QUERY_JOBS = 6
MAX_COUNT_ONLY_MONTHS = 36
_CONCEPT = re.compile(r"C[0-9]+-[A-Z0-9_]+\Z")


def _validated_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        raise ValueError("CMR_DATE_INVALID") from None


def build_search_params(collection_id: str, aoi_geometry: Any,
                        start: str, end: str, *, page_size: int = 100) -> dict[str, Any]:
    if not isinstance(collection_id, str) or not _CONCEPT.fullmatch(collection_id):
        raise ValueError("CMR_COLLECTION_ID_INVALID")
    first, last = _validated_date(start), _validated_date(end)
    if last < first:
        raise ValueError("CMR_DATE_RANGE_INVALID")
    if type(page_size) is not int or not 1 <= page_size <= MAX_PAGE_SIZE:
        raise ValueError("CMR_QUERY_LIMIT_INVALID")
    try:
        geom = shape(aoi_geometry) if isinstance(aoi_geometry, dict) else aoi_geometry
        if geom.is_empty or not geom.is_valid or geom.geom_type not in {"Polygon", "MultiPolygon"}:
            raise ValueError
        minx, miny, maxx, maxy = map(float, geom.bounds)
    except Exception:
        raise ValueError("CMR_AOI_GEOMETRY_INVALID") from None
    if (not all(map(math.isfinite, (minx, miny, maxx, maxy)))
            or minx < -180 or maxx > 180 or miny < -90 or maxy > 90
            or minx >= maxx or miny >= maxy):
        raise ValueError("CMR_AOI_BOUNDS_INVALID")
    return {
        "collection_concept_id": collection_id,
        "bounding_box": ",".join(f"{value:g}" for value in (minx, miny, maxx, maxy)),
        "temporal": f"{first.isoformat()}T00:00:00Z,{last.isoformat()}T23:59:59Z",
        "page_size": page_size,
    }


def _read_bounded(response: Any, limit: int) -> bytes:
    chunks: list[bytes] = []
    size = 0
    iterator = response.iter_content(chunk_size=64_000) if callable(getattr(response, "iter_content", None)) else [response.content]
    for chunk in iterator:
        if not chunk:
            continue
        size += len(chunk)
        if size > limit:
            raise ValueError("CMR_RESPONSE_SIZE_LIMIT")
        chunks.append(chunk)
    return b"".join(chunks)


def search_collection(collection_id: str, aoi_geometry: Any, start: str, end: str, *,
                      session: Any = None, page_size: int = 100,
                      max_pages: int = 10, max_results: int = 1_000,
                      max_response_bytes: int = MAX_RESPONSE_BYTES,
                      max_total_response_bytes: int = 20_000_000) -> dict[str, Any]:
    if (type(max_pages) is not int or not 1 <= max_pages <= MAX_PAGES
            or type(max_results) is not int or not 1 <= max_results <= MAX_RESULTS
            or type(max_response_bytes) is not int or not 1 <= max_response_bytes <= MAX_RESPONSE_BYTES
            or type(max_total_response_bytes) is not int
            or not max_response_bytes <= max_total_response_bytes <= MAX_TOTAL_RESPONSE_BYTES):
        raise ValueError("CMR_QUERY_LIMIT_INVALID")
    params = build_search_params(collection_id, aoi_geometry, start, end, page_size=page_size)
    client = session or requests.Session()
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    search_after = None
    hits = None
    pages = 0
    total_response_bytes = 0
    search_tokens: set[str] = set()
    stop_reason = "NO_MORE_PAGES"
    while pages < max_pages:
        headers = {"Accept": "application/json", "User-Agent": "AI-SU/CMR-metadata-preflight"}
        if search_after:
            headers["CMR-Search-After"] = search_after
        response = client.get(CMR_URL, params=params, headers=headers,
                              timeout=(5, 30), stream=True)
        try:
            response.raise_for_status()
            raw = _read_bounded(response, max_response_bytes)
            total_response_bytes += len(raw)
            if total_response_bytes > max_total_response_bytes:
                raise ValueError("CMR_TOTAL_RESPONSE_SIZE_LIMIT")
            try:
                payload = json.loads(raw)
            except (TypeError, json.JSONDecodeError):
                raise ValueError("CMR_RESPONSE_INVALID_JSON") from None
        except ValueError:
            raise
        except requests.RequestException:
            raise
        except Exception as exc:
            raise RuntimeError(f"CMR_RESPONSE_INVALID:{type(exc).__name__}") from None
        finally:
            close = getattr(response, "close", None)
            if callable(close):
                close()
        feed = payload.get("feed") if isinstance(payload, dict) else None
        entries = feed.get("entry") if isinstance(feed, dict) else None
        if not isinstance(entries, list):
            raise ValueError("CMR_RESPONSE_SCHEMA_INVALID")
        pages += 1
        raw_hits = _header(response.headers, "CMR-Hits")
        if raw_hits is not None:
            try:
                hits = int(raw_hits)
            except (TypeError, ValueError):
                raise ValueError("CMR_HITS_HEADER_INVALID") from None
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            normalized = _normalize_entry(entry)
            identity = normalized.get("id")
            if isinstance(identity, str) and identity not in seen:
                seen.add(identity)
                rows.append(normalized)
                if len(rows) >= max_results:
                    break
        search_after = _header(response.headers, "CMR-Search-After")
        if search_after:
            if len(search_after) > 4_096:
                raise ValueError("CMR_SEARCH_AFTER_HEADER_INVALID")
            if search_after in search_tokens:
                raise ValueError("CMR_PAGINATION_STALLED")
            search_tokens.add(search_after)
        if len(rows) >= max_results and search_after:
            stop_reason = "MAX_RESULTS_REACHED"
            break
        if not search_after:
            stop_reason = "NO_MORE_PAGES"
            break
    else:
        stop_reason = "MAX_PAGES_REACHED"
    truncated = stop_reason != "NO_MORE_PAGES"
    return {
        "collection_concept_id": collection_id,
        "query": params,
        "cmr_hits": hits,
        "pages_read": pages,
        "response_bytes": total_response_bytes,
        "granules": rows,
        "truncated": truncated,
        "stop_reason": stop_reason,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "assets_downloaded": 0,
    }


def query_monthly_counts(collection_id: str, aoi_geometry: Any,
                         start: str, end: str, *, session: Any = None) -> list[dict[str, Any]]:
    """Return a compact month-by-month CMR bbox-hit calendar, without asset access.

    The range must cover whole calendar months. Each month uses one CMR page
    with at most one metadata record; CMR-Hits is preserved separately as the
    catalogue's bbox-query count, not an AOI-intersection or water-area count.
    """
    first, last = _validated_date(start), _validated_date(end)
    if last < first or first.day != 1:
        raise ValueError("CMR_MONTH_RANGE_MUST_ALIGN_TO_CALENDAR_MONTHS")
    last_day = date(last.year + (last.month == 12), last.month % 12 + 1, 1) - timedelta(days=1)
    if last != last_day:
        raise ValueError("CMR_MONTH_RANGE_MUST_ALIGN_TO_CALENDAR_MONTHS")
    months: list[tuple[date, date]] = []
    cursor = first
    while cursor <= last:
        next_month = date(cursor.year + (cursor.month == 12), cursor.month % 12 + 1, 1)
        months.append((cursor, next_month - timedelta(days=1)))
        cursor = next_month
    if not 1 <= len(months) <= MAX_COUNT_ONLY_MONTHS:
        raise ValueError("CMR_MONTH_COUNT_LIMIT_EXCEEDED")
    rows = []
    for month_start, month_end in months:
        result = search_collection(
            collection_id, aoi_geometry, month_start.isoformat(), month_end.isoformat(),
            session=session, page_size=1, max_pages=1, max_results=1,
            max_response_bytes=256_000, max_total_response_bytes=256_000,
        )
        if result["cmr_hits"] is None:
            raise ValueError("CMR_HITS_HEADER_MISSING")
        sample = result["granules"][0] if result["granules"] else {}
        rows.append({
            "month": month_start.strftime("%Y-%m"),
            "cmr_bbox_query_hits": result["cmr_hits"],
            "sample_granule_id": sample.get("id"),
            "sample_time_start": sample.get("time_start"),
            "metadata_sample_truncated": bool(result["truncated"] or result["cmr_hits"] > len(result["granules"])),
        })
    return rows


def _header(headers: Any, name: str) -> str | None:
    if not headers:
        return None
    for key, value in headers.items():
        if str(key).casefold() == name.casefold():
            return str(value)
    return None


def _normalize_entry(entry: dict[str, Any]) -> dict[str, Any]:
    fields = ("id", "concept_id", "collection_concept_id", "granule_ur", "producer_granule_id",
              "dataset_id", "title", "time_start", "time_end", "updated", "revision_date",
              "revision_id", "granule_size", "cloud_cover", "day_night_flag", "polygons", "boxes")
    row = {key: entry[key] for key in fields if key in entry}
    links = []
    for item in entry.get("links") or []:
        if not isinstance(item, dict):
            continue
        rel = str(item.get("rel") or "")
        if "data#" in rel or "s3#" in rel:
            links.append({key: item[key] for key in ("href", "rel", "title", "type", "hreflang") if key in item})
    row["data_links"] = links
    return row


def _cmr_polygon(value: Any):
    """Parse longitude/latitude polygon coordinate pairs from CMR metadata."""
    if isinstance(value, str):
        try:
            numbers = [float(part) for part in value.replace(",", " ").split()]
        except ValueError:
            return None
        if len(numbers) < 8 or len(numbers) % 2:
            return None
        pairs = list(zip(numbers[::2], numbers[1::2]))
    elif isinstance(value, list):
        try:
            pairs = [(float(pair[0]), float(pair[1])) for pair in value]
        except (TypeError, ValueError, IndexError):
            return None
    else:
        return None
    coordinates = pairs
    if any(not (-180 <= x <= 180 and -90 <= y <= 90) for x, y in coordinates):
        return None
    try:
        from shapely.geometry import Polygon
        candidate = Polygon(coordinates)
        return candidate if not candidate.is_empty and candidate.is_valid else None
    except Exception:
        return None


def _entry_footprints(entry: dict[str, Any]) -> tuple[list[Any], list[Any]]:
    polygons: list[Any] = []
    raw_polygons = entry.get("polygons") or []
    if isinstance(raw_polygons, str):
        raw_polygons = [raw_polygons]
    for item in raw_polygons:
        # CMR commonly wraps each polygon string in a one-element list.
        candidate = _cmr_polygon(item[0] if isinstance(item, list) and len(item) == 1 else item)
        if candidate is not None:
            polygons.append(candidate)
    boxes: list[Any] = []
    raw_boxes = entry.get("boxes") or []
    if isinstance(raw_boxes, str):
        raw_boxes = [raw_boxes]
    for item in raw_boxes:
        try:
            values = [float(part) for part in str(item).split()]
            if len(values) != 4:
                continue
            min_lat, min_lon, max_lat, max_lon = values
            if -90 <= min_lat < max_lat <= 90 and -180 <= min_lon < max_lon <= 180:
                boxes.append(box(min_lon, min_lat, max_lon, max_lat))
        except (TypeError, ValueError):
            continue
    return polygons, boxes


def filter_granules_to_aoi(entries: list[dict[str, Any]], aoi_geometry: Any) -> list[dict[str, Any]]:
    aoi = shape(aoi_geometry) if isinstance(aoi_geometry, dict) else aoi_geometry
    result = []
    for entry in entries:
        polygons, boxes = _entry_footprints(entry)
        if any(footprint.intersects(aoi) for footprint in polygons):
            result.append({**entry, "spatial_match": "INTERSECTS_FOOTPRINT"})
        elif any(footprint.intersects(aoi) for footprint in boxes):
            result.append({**entry, "spatial_match": "BBOX_CANDIDATE_ONLY"})
    return result


def summarize_months(entries: list[dict[str, Any]], start: str, end: str) -> list[dict[str, Any]]:
    first, last = _validated_date(start), _validated_date(end)
    if last < first:
        raise ValueError("CMR_DATE_RANGE_INVALID")
    counts: dict[str, dict[str, int]] = {}
    cursor = first.replace(day=1)
    while cursor <= last:
        counts[cursor.strftime("%Y-%m")] = {"footprint_intersections": 0, "bbox_candidates_only": 0}
        cursor = date(cursor.year + (cursor.month == 12), cursor.month % 12 + 1, 1)
    for entry in entries:
        acquired = entry.get("time_start")
        try:
            month = datetime.fromisoformat(str(acquired).replace("Z", "+00:00")).strftime("%Y-%m")
        except (TypeError, ValueError):
            month = "UNKNOWN_DATE"
        row = counts.setdefault(month, {"footprint_intersections": 0, "bbox_candidates_only": 0})
        if entry.get("spatial_match") == "INTERSECTS_FOOTPRINT":
            row["footprint_intersections"] += 1
        elif entry.get("spatial_match") == "BBOX_CANDIDATE_ONLY":
            row["bbox_candidates_only"] += 1
    return [{"month": month, **counts[month]} for month in sorted(counts)]


def load_component_geometry(aoi_root: Path, component_id: str) -> dict:
    from backend.eo.aoi_registry import load_registry, select_component

    registry = load_registry(Path(aoi_root))
    component = select_component(registry, component_id=component_id)
    return {**component, "geometry": shape(component["geometry"])}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--aoi", action="append", required=True, help="Registered AOI component_id; repeatable")
    parser.add_argument("--start", required=True, help="Inclusive ISO date")
    parser.add_argument("--end", required=True, help="Inclusive ISO date")
    parser.add_argument("--collection", action="append", choices=sorted(COLLECTIONS), required=True,
                        help="Collection key; repeat explicitly to compare both products")
    parser.add_argument("--page-size", type=int, default=100)
    parser.add_argument("--max-pages", type=int, default=10)
    parser.add_argument("--max-results", type=int, default=1_000)
    parser.add_argument("--monthly-counts-only", action="store_true",
                        help="One AOI and collection only; store compact CMR-Hits counts for each full month (max 36 months)")
    parser.add_argument("--output", type=Path, required=True, help="New JSON output path")
    parser.add_argument("--aoi-root", type=Path, default=Path("backend/resources/open-water-aois"),
                        help="Directory containing the checksum-verified v1 registry and GeoJSON")
    args = parser.parse_args(argv)
    if len(set(args.aoi)) != len(args.aoi) or len(set(args.collection)) != len(args.collection):
        parser.error("duplicate AOIs or collections are not allowed")
    if args.monthly_counts_only and (len(args.aoi) != 1 or len(args.collection) != 1):
        parser.error("--monthly-counts-only requires exactly one --aoi and one --collection")
    if not 1 <= len(args.aoi) * len(args.collection) <= MAX_QUERY_JOBS:
        parser.error(f"query count must be between 1 and {MAX_QUERY_JOBS}")
    output = args.output.resolve()
    if output.exists():
        parser.error("output already exists; choose a new path to preserve previous evidence")
    results = []
    for component_id in args.aoi:
        component = load_component_geometry(args.aoi_root, component_id)
        for collection_key in args.collection:
            collection_id = COLLECTIONS[collection_key]
            try:
                if args.monthly_counts_only:
                    monthly_counts = query_monthly_counts(
                        collection_id, component["geometry"], args.start, args.end
                    )
                    results.append({
                        "component_id": component_id,
                        "object_scope": component["object_scope"],
                        "geometry_sha256": component["geometry_sha256"],
                        "collection_key": collection_key,
                        "collection_concept_id": collection_id,
                        "query_mode": "MONTHLY_CMR_HITS_ONLY",
                        "monthly_counts": monthly_counts,
                        "assets_downloaded": 0,
                    })
                    continue
                search = search_collection(collection_id, component["geometry"], args.start, args.end,
                                           page_size=args.page_size, max_pages=args.max_pages,
                                           max_results=args.max_results)
            except requests.RequestException as exc:
                response = getattr(exc, "response", None)
                print(json.dumps({"status": "CMR_UNAVAILABLE", "component_id": component_id,
                                  "collection_key": collection_key,
                                  "error_type": type(exc).__name__,
                                  "http_status": getattr(response, "status_code", None),
                                  "output_written": False, "assets_downloaded": 0},
                                 ensure_ascii=False), file=sys.stderr)
                return 2
            except ValueError as exc:
                print(json.dumps({"status": "CMR_INVALID_RESPONSE", "component_id": component_id,
                                  "collection_key": collection_key, "error_code": str(exc),
                                  "output_written": False, "assets_downloaded": 0},
                                 ensure_ascii=False), file=sys.stderr)
                return 2
            spatial = filter_granules_to_aoi(search["granules"], component["geometry"])
            results.append({"component_id": component_id, "object_scope": component["object_scope"],
                            "geometry_sha256": component["geometry_sha256"],
                            "collection_key": collection_key, "collection_concept_id": collection_id,
                            "cmr_hits_for_bbox_query": search["cmr_hits"],
                            "granule_candidates_returned": len(search["granules"]),
                            "spatially_intersecting_or_conservative_candidates": len(spatial),
                            "granules": spatial, "truncated": search["truncated"],
                            "stop_reason": search["stop_reason"], "pages_read": search["pages_read"],
                            "monthly_summary": summarize_months(spatial, args.start, args.end),
                            "assets_downloaded": 0})
    report = {"schema": "ai-su-opera-cmr-preflight/v1",
              "generated_at": datetime.now(timezone.utc).isoformat(),
              "catalogue_only": True, "assets_downloaded": 0,
              "query_mode": "MONTHLY_CMR_HITS_ONLY" if args.monthly_counts_only else "GRANULE_METADATA",
              "scientific_validation": "COMPUTED_UNVALIDATED",
              "results": results,
              "limitations": ["CMR bbox counts are candidate counts, not exact AOI counts.",
                              "Entries with polygons are locally intersected; bbox-only entries remain conservative candidates.",
                              "Catalogue presence does not prove usable raster assets or valid water observations."]}
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(json.dumps({"output": str(output), "queries": len(results),
                      "assets_downloaded": 0,
                      "truncated_queries": sum(item.get("truncated", False) for item in results)},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
