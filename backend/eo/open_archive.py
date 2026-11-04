"""Anonymous, bounded Sentinel-2 COG discovery for full-territory processing.

Preserve declared STAC calibration, but never subtract an original offset a
second time from explicitly harmonized COGs. Ambiguous nonzero offsets require
source verification. No account or private data needed.
"""
from __future__ import annotations

import hashlib
import json
import math
import time
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlparse

import httpx
from shapely.geometry import shape
from shapely.errors import ShapelyError

SEARCH_URL = "https://earth-search.aws.element84.com/v1/search"
COLLECTIONS = {"sentinel-2-l2a", "sentinel-2-c1-l2a"}
ASSET_HOSTS = {"sentinel-cogs.s3.us-west-2.amazonaws.com", "e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com"}
SOURCE_DOCUMENTATION = "https://github.com/Element84/earth-search/blob/main/docs/collections/sentinel-2-l2a.md"
MAX_PAGE_BYTES = 8_000_000
MAX_CATALOGUE_ATTEMPTS = 8
RADIOMETRY_POLICY = "earthsearch-cog-applied-offset-v2"


def _finite(value) -> bool:
    return not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value)


def safe_open_asset(href: str) -> bool:
    parsed = urlparse(href)
    return (parsed.scheme == "https" and parsed.hostname in ASSET_HOSTS and parsed.port in {None, 443}
            and not any((parsed.username, parsed.password, parsed.query, parsed.fragment))
            and parsed.path.startswith(("/sentinel-s2-l2a-cogs/", "/sentinel-2-c1-l2a/"))
            and parsed.path.lower().endswith(".tif"))


def scene_footprint(item: dict):
    """Require a valid nonempty polygon in GeoJSON's WGS84 coordinate domain."""
    try:
        polygon = shape(item["geometry"])
        west, south, east, north = polygon.bounds
        if (polygon.geom_type not in {"Polygon", "MultiPolygon"} or polygon.is_empty or not polygon.is_valid
                or not (-180 <= west <= east <= 180 and -90 <= south <= north <= 90)):
            raise ValueError()
        return polygon
    except (ValueError, TypeError, KeyError, AttributeError, ShapelyError):
        raise ValueError("OPEN_INVALID_SCENE_FOOTPRINT") from None


def normalize_open_scene(item: dict, *, radiometry_evidence: dict | None = None) -> dict:
    collection = item.get("collection")
    if collection not in COLLECTIONS or item.get("type") != "Feature" or not item.get("id"):
        raise ValueError("OPEN_UNSUPPORTED_STAC_ITEM")
    properties = item.get("properties") or {}
    acquired = str(properties.get("datetime") or "")
    try:
        parsed = datetime.fromisoformat(acquired.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            raise ValueError()
        polygon = scene_footprint(item)
    except (ValueError, TypeError, KeyError):
        raise ValueError("OPEN_INVALID_SCENE_SPACE_TIME") from None
    assets = item.get("assets") or {}
    if not {"green", "nir", "scl"} <= assets.keys():
        raise ValueError("OPEN_REQUIRED_COG_BANDS_MISSING")
    verified = None
    if radiometry_evidence is not None:
        from .source_radiometry import validated_offsets
        verified = validated_offsets(item, radiometry_evidence)
    bands = {}
    for key in ("green", "nir", "scl"):
        asset = assets[key]
        href = str(asset.get("href") or "")
        if not safe_open_asset(href) or "cloud-optimized" not in str(asset.get("type") or ""):
            raise ValueError("OPEN_UNTRUSTED_OR_NON_COG_ASSET")
        rasters = asset.get("raster:bands") or []
        if len(rasters) != 1 or not isinstance(rasters[0], dict):
            raise ValueError("OPEN_BAND_CALIBRATION_REQUIRED")
        calibration = rasters[0]
        nodata = calibration.get("nodata")
        scale, offset = (1.0, 0.0) if key == "scl" else (calibration.get("scale"), calibration.get("offset"))
        if not _finite(nodata) or not _finite(scale) or scale <= 0 or not _finite(offset):
            raise ValueError("OPEN_BAND_CALIBRATION_REQUIRED")
        if abs(offset) > 1 or scale > 1:
            raise ValueError("OPEN_BAND_CALIBRATION_OUTSIDE_REFLECTANCE_RANGE")
        declared_offset = offset
        if key != "scl" and verified is not None:
            offset = verified[key]
        elif key != "scl" and offset != 0:
            # Exact same-product JP2/COG probes confirmed1000DN was already
            # subtracted despite raster:bands still declaring -0.1. Keep both
            # declarations for provenance; do not infer from baseline alone.
            if (properties.get("earthsearch:boa_offset_applied") is not True
                    or not math.isclose(scale, .0001, rel_tol=0, abs_tol=1e-12)
                    or not math.isclose(offset, -.1, rel_tol=0, abs_tol=1e-12)):
                raise ValueError("OPEN_RADIOMETRY_VERIFICATION_REQUIRED")
            offset = 0.
        bands[key] = {"href": href, "band": 1, "scale": float(scale), "offset": float(offset),
                      "declared_offset": float(declared_offset), "nodata": nodata}
    radiometry = {key: {name: value[name] for name in ("scale", "offset", "declared_offset", "nodata")}
                  for key, value in bands.items()}
    canonical = json.dumps(item, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return {"scene_id": str(item["id"]), "collection": collection, "provider": "earth_search_open",
            "acquisition_datetime": acquired, "geometry": item["geometry"], "bbox": list(polygon.bounds),
            "cloud_cover": properties.get("eo:cloud_cover"), "processing_baseline": properties.get("s2:processing_baseline"),
            "bands": bands, "metadata_sha256": hashlib.sha256(canonical).hexdigest(),
            "radiometry_fingerprint": hashlib.sha256(json.dumps(radiometry, sort_keys=True).encode()).hexdigest(),
            "radiometry_policy": RADIOMETRY_POLICY,
            **({"radiometry_evidence": radiometry_evidence} if radiometry_evidence is not None else {}),
            "source_url": f"https://earth-search.aws.element84.com/v1/collections/{collection}/items/{item['id']}",
            "source_documentation": SOURCE_DOCUMENTATION, "requires_credentials": False,
            "raw_metadata": item}


class OpenArchive:
    def __init__(self, *, client: httpx.Client | None = None, radiometry_root: Path | None = None):
        self.client = client or httpx.Client(timeout=30, follow_redirects=False)
        self.owns_client = client is None
        self.radiometry_root = Path(radiometry_root) if radiometry_root is not None else None

    def close(self):
        if self.owns_client:
            self.client.close()

    def _read_catalogue_page(self, body: dict) -> tuple[bytes, int]:
        """Read one page with bounded retries for transport/429/5xx failures."""
        for attempt in range(1, MAX_CATALOGUE_ATTEMPTS + 1):
            try:
                with self.client.stream("POST", SEARCH_URL, json=body) as response:
                    response.raise_for_status()
                    if "json" not in response.headers.get("content-type", "").lower():
                        raise ValueError("OPEN_CATALOGUE_NOT_JSON")
                    encoded = bytearray()
                    for chunk in response.iter_bytes():
                        encoded.extend(chunk)
                        if len(encoded) > MAX_PAGE_BYTES:
                            raise ValueError("OPEN_CATALOGUE_PAGE_TOO_LARGE")
                return bytes(encoded), attempt
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code != 429 and exc.response.status_code < 500:
                    raise
                transient = exc
            except httpx.TransportError as exc:
                transient = exc
            if attempt == MAX_CATALOGUE_ATTEMPTS:
                raise transient
            time.sleep(min(30.0, 2.0 ** (attempt - 1)))
        raise AssertionError("unreachable")

    def discover(self, geometry: dict, start: str, end: str, *, collection: str = "sentinel-2-l2a",
                 page_size: int = 50, max_pages: int = 100, max_scenes: int = 5000) -> dict:
        first, last = date.fromisoformat(start), date.fromisoformat(end)
        if collection not in COLLECTIONS or last < first or (last - first).days > 366 * 5:
            raise ValueError("OPEN_INVALID_DISCOVERY_PERIOD_OR_COLLECTION")
        if not 1 <= page_size <= 100 or not 1 <= max_pages <= 200 or not 1 <= max_scenes <= 10000:
            raise ValueError("OPEN_DISCOVERY_BUDGET_INVALID")
        polygon = shape(geometry)
        if polygon.geom_type not in {"Polygon", "MultiPolygon"} or polygon.is_empty or not polygon.is_valid:
            raise ValueError("OPEN_POLYGON_REQUIRED")
        west, south, east, north = polygon.bounds
        if not (46 <= west <= east <= 88 and 40 <= south <= north <= 56):
            raise ValueError("OPEN_DISCOVERY_OUTSIDE_KAZAKHSTAN_EXTENT")
        # Bbox is transport-only; the exact original AOI is retained for all
        # scientific clipping and area counts by the tiled processing worker.
        base = {"collections": [collection], "bbox": [west, south, east, north],
                "datetime": f"{start}T00:00:00Z/{end}T23:59:59Z", "limit": page_size}
        body, scenes, rejected, seen, request_fingerprints = dict(base), [], [], set(), set()
        duplicates, pages, next_request = 0, 0, None
        excluded_outside_aoi = 0
        request_attempts = transient_retries = 0
        while pages < max_pages:
            fingerprint = json.dumps(body, sort_keys=True, separators=(",", ":"))
            if fingerprint in request_fingerprints:
                raise ValueError("OPEN_PAGINATION_LOOP")
            request_fingerprints.add(fingerprint)
            encoded, attempts = self._read_catalogue_page(body)
            request_attempts += attempts
            transient_retries += attempts - 1
            payload = json.loads(encoded)
            pages += 1
            if not isinstance(payload, dict) or not isinstance(payload.get("features"), list):
                raise ValueError("OPEN_CATALOGUE_SCHEMA_CHANGED")
            for raw in payload["features"]:
                if not isinstance(raw, dict):
                    raise ValueError("OPEN_CATALOGUE_SCHEMA_CHANGED")
                identity = (raw.get("collection"), raw.get("id"))
                if identity in seen:
                    duplicates += 1
                    continue
                seen.add(identity)
                # The transport bbox can contain holes/gaps far outside the
                # actual AOI. Such scenes cannot contribute any requested
                # pixel, so their band/calibration errors must not poison the
                # catalogue. Invalid footprints still reach strict validation.
                try:
                    footprint = scene_footprint(raw)
                    valid_footprint = True
                except ValueError:
                    valid_footprint = False
                if valid_footprint and not footprint.intersects(polygon):
                    excluded_outside_aoi += 1
                    continue
                try:
                    evidence = None
                    if self.radiometry_root is not None:
                        from .source_radiometry import load_evidence
                        evidence = load_evidence(self.radiometry_root, raw)
                    normalized = normalize_open_scene(raw, radiometry_evidence=evidence)
                    if normalized["collection"] != collection:
                        raise ValueError("OPEN_UNEXPECTED_COLLECTION")
                    acquired = date.fromisoformat(normalized["acquisition_datetime"][:10])
                    if not first <= acquired <= last:
                        raise ValueError("OPEN_SCENE_OUTSIDE_REQUESTED_PERIOD")
                    if not shape(normalized["geometry"]).intersects(polygon):
                        continue
                    scenes.append(normalized)
                except ValueError as exc:
                    rejected.append({"scene_id": raw.get("id"), "reason": str(exc)})
            next_link = next((link for link in payload.get("links", []) if link.get("rel") == "next"), None)
            if next_link is None:
                next_request = None
                break
            if next_link.get("href") != SEARCH_URL or next_link.get("method", "GET").upper() != "POST":
                raise ValueError("OPEN_UNTRUSTED_PAGINATION_LINK")
            supplied = next_link.get("body") or {}
            if not isinstance(supplied, dict) or len(json.dumps(supplied)) > 16000:
                raise ValueError("OPEN_INVALID_PAGINATION_BODY")
            for name, value in base.items():
                if name in supplied and supplied[name] != value:
                    raise ValueError("OPEN_PAGINATION_CHANGED_QUERY_SCOPE")
            body = {**base, **supplied}
            next_request = {"method": "POST", "url": SEARCH_URL, "body": body}
            if len(scenes) >= max_scenes:
                break
        # Never silently cut off results and call a budgeted search complete.
        if len(scenes) > max_scenes:
            raise ValueError("OPEN_PAGE_EXCEEDS_SCENE_BUDGET_RETRY_SMALLER_PAGES")
        return {"provider": "earth_search_open", "state": "PARTIAL" if next_request else "COMPLETE",
                "start": start, "end": end, "collection": collection, "scenes": sorted(scenes, key=lambda row: (row["acquisition_datetime"], row["scene_id"])),
                "rejected": rejected, "duplicate_count": duplicates, "pages_read": pages,
                "excluded_outside_aoi_count": excluded_outside_aoi,
                "request_attempt_count": request_attempts, "transient_retry_count": transient_retries,
                "next_request": next_request, "blockers": ["DISCOVERY_BUDGET_REACHED"] if next_request else [],
                "requires_credentials": False, "licence_documentation": "https://registry.opendata.aws/sentinel-2-l2a-cogs/"}
