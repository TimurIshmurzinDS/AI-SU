"""Bounded, provider-independent EO discovery and AOI raster access."""
from __future__ import annotations

from datetime import datetime
import json
import re
from typing import Any, Protocol
from urllib.parse import urlparse

import httpx
from shapely.geometry import shape

from .models import EOAsset, EOScene, RasterWindow
from .raster_backend import read_aoi_window
from .config import EOConfig, load_eo_config
from .diagnostics import sanitize_remote_error

STAC_URL = "https://stac.dataspace.copernicus.eu/v1"
COLLECTION = "sentinel-2-l2a"
MAX_SCENES = 12
MAX_PIXELS = 4_000_000
ALLOWED_ASSET_HOSTS = {"eodata.dataspace.copernicus.eu", "zipper.dataspace.copernicus.eu"}
SAFE_RASTER_DOMAIN_ERRORS = {
    "RASTERIO_NOT_INSTALLED", "RASTER_CRS_OR_BAND_MISSING",
    "AOI_OUTSIDE_SCENE", "AOI_RASTER_WINDOW_LIMIT",
    "GREEN_BAND_REQUIRED_FIRST", "MISSING_REQUIRED_BANDS",
    "RADIOMETRY_METADATA_REQUIRED", "UNSUPPORTED_PROCESSING_BASELINE",
}


def _stac_search_geometry(aoi: dict[str, Any]) -> dict[str, Any]:
    """Bound transport geometry size without changing the scientific AOI.

    CDSE's edge rejects otherwise valid, very detailed GeoJSON request bodies.
    Processing still clips against the original validated AOI; this simplified
    copy is used only to discover candidate scenes.
    """
    geometry = shape(aoi)
    if len(json.dumps(aoi, separators=(",", ":"))) <= 12_000:
        return aoi
    for tolerance in (0.00005, 0.0001, 0.0002, 0.0003, 0.0005):
        simplified = geometry.simplify(tolerance, preserve_topology=True)
        if simplified.is_empty or simplified.geom_type not in {"Polygon", "MultiPolygon"}:
            continue
        candidate = simplified.__geo_interface__
        area_drift = abs(simplified.area - geometry.area) / max(geometry.area, 1e-12)
        if len(json.dumps(candidate, separators=(",", ":"))) <= 12_000 and area_drift <= 0.02:
            return candidate
    raise ValueError("STAC_SEARCH_GEOMETRY_AREA_DRIFT")

_SENTINEL_2_L2A_ID = re.compile(
    r"^S2[ABCD]_MSIL2A_\d{8}T\d{6}_N(?P<baseline>\d{4})_R\d{3}_T[A-Z0-9]{5}_\d{8}T\d{6}$"
)


def sentinel_l2a_radiometry(scene_id: str, metadata: dict[str, Any] | None = None) -> dict[str, Any]:
    """Return an explicit Sentinel-2 L2A reflectance profile or block processing.

    The preferred source is a STAC processing-baseline property.  CDSE does not
    expose it on every item, so the official Sentinel product identifier is the
    deterministic fallback.  This is deliberately limited to Sentinel-2 L2A;
    arbitrary uploads never receive inferred band or radiometry metadata.
    """
    raw = (metadata or {}).get("processing_baseline")
    source = (metadata or {}).get("processing_baseline_source")
    if raw is None:
        match = _SENTINEL_2_L2A_ID.fullmatch(scene_id)
        if match:
            raw = int(match.group("baseline")) / 100
            source = "sentinel_product_identifier"
    if raw is None:
        raise RuntimeError("RADIOMETRY_METADATA_REQUIRED")
    try:
        baseline = float(str(raw).lstrip("Nn"))
    except ValueError:
        raise RuntimeError("UNSUPPORTED_PROCESSING_BASELINE") from None
    if not 0 < baseline < 100:
        raise RuntimeError("UNSUPPORTED_PROCESSING_BASELINE")
    return {
        "processing_baseline": baseline,
        "processing_baseline_source": source or "stac_property",
        "scale": 0.0001,
        "offset": -0.1 if baseline >= 4.0 else 0.0,
        "profile": "sentinel-2-l2a-boa-baseline-v1",
    }


class EOProviderAdapter(Protocol):
    def search_scenes(self, aoi: dict, start: str, end: str, limit: int = 8) -> list[EOScene]: ...
    def get_scene_metadata(self, scene: EOScene) -> dict[str, Any]: ...
    def resolve_assets(self, scene: EOScene) -> dict[str, EOAsset]: ...
    def fetch_aoi_window(self, scene: EOScene, aoi: dict) -> RasterWindow: ...
    def healthcheck(self) -> dict[str, Any]: ...


def normalize_item(item: dict[str, Any]) -> EOScene:
    properties = item.get("properties") or {}
    if item.get("collection", COLLECTION) != COLLECTION:
        raise ValueError("UNEXPECTED_STAC_COLLECTION")
    assets = {
        key: EOAsset(key, value["href"], value.get("type"),
                     tuple(b.get("name", "") for b in value.get("eo:bands", [])))
        for key, value in (item.get("assets") or {}).items()
        if isinstance(value, dict) and isinstance(value.get("href"), str)
    }
    bbox = item.get("bbox") or shape(item["geometry"]).bounds
    if len(bbox) != 4 or not item.get("id") or not properties.get("datetime"):
        raise ValueError("Incomplete STAC item")
    self_link = next((link.get("href") for link in item.get("links") or []
                      if link.get("rel") == "self" and isinstance(link.get("href"), str)), None)
    metadata = {"platform": properties.get("platform"),
                "processing_level": properties.get("processing:level"),
                "processing_baseline": (properties.get("s2:processing_baseline")
                                        or properties.get("processing:baseline")),
                "processing_baseline_source": "stac_property"}
    try:
        metadata.update(sentinel_l2a_radiometry(str(item["id"]), metadata))
    except RuntimeError:
        # Discovery/preview remains useful, but processing will be blocked until
        # an explicit radiometry profile can be established.
        metadata["processing_baseline_source"] = None
    return EOScene(
        provider="copernicus_dataspace", collection=item.get("collection", COLLECTION),
        scene_id=item["id"], acquisition_datetime=properties["datetime"],
        bbox=tuple(float(v) for v in bbox), geometry=item["geometry"],
        cloud_cover=properties.get("eo:cloud_cover"), assets=assets,
        source_url=self_link or f"{STAC_URL}/collections/{COLLECTION}/items/{item['id']}",
        metadata=metadata,
    )


def rank_scenes(scenes: list[EOScene], aoi: dict, target_date: str) -> list[EOScene]:
    footprint = shape(aoi)
    target = datetime.fromisoformat(target_date[:10])

    def key(scene: EOScene):
        available = len({"B03_10m", "B08_10m"} & set(scene.assets))
        overlap = shape(scene.geometry).intersection(footprint).area / max(footprint.area, 1e-12)
        cloud = float(scene.cloud_cover) if scene.cloud_cover is not None else 101.0
        days = abs((datetime.fromisoformat(scene.acquisition_datetime[:10]) - target).days)
        return (-available, -overlap, cloud, days, scene.scene_id)

    return sorted(scenes, key=key)


def _safe_asset_href(href: str) -> bool:
    parsed = urlparse(href)
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        return False
    if parsed.scheme == "s3":
        return parsed.netloc == "eodata" and parsed.path.startswith("/Sentinel-2/MSI/L2A/")
    return parsed.scheme == "https" and parsed.hostname in ALLOWED_ASSET_HOSTS


class CopernicusDataSpaceAdapter:
    def __init__(self, client: httpx.Client | None = None, *, enabled: bool = False,
                 config: EOConfig | None = None):
        self.client = client or httpx.Client(timeout=20)
        self.enabled = enabled
        self.config = config or load_eo_config()

    def healthcheck(self) -> dict[str, Any]:
        # No implicit network request or secret serialization in the status path.
        state = "DISABLED" if not self.enabled else "CONFIGURED"
        return {"configured": self.enabled, "enabled": self.enabled,
                "state": state, "provider": "copernicus_stac", "endpoint": STAC_URL,
                "credentials_configured": self.config.credentials_configured,
                "stac_reachable": False, "asset_access_ready": False,
                "raster_backend": "rasterio"}

    def search_scenes(self, aoi: dict, start: str, end: str, limit: int = 8) -> list[EOScene]:
        payload = self.search_raw_items(aoi, start, end, limit)
        scenes = [normalize_item(item) for item in payload.get("features", [])]
        return rank_scenes(scenes, aoi, start)

    def search_raw_items(self, aoi: dict, start: str, end: str, limit: int = 8) -> dict[str, Any]:
        if not self.enabled:
            raise RuntimeError("EO_PROVIDER_DISABLED")
        if not 1 <= limit <= MAX_SCENES or start > end:
            raise ValueError("Invalid bounded scene search")
        geometry = shape(aoi)
        if geometry.is_empty or geometry.geom_type not in {"Polygon", "MultiPolygon"}:
            raise ValueError("Polygon AOI required")
        search_geometry = _stac_search_geometry(aoi)
        response = self.client.post(
            f"{self.config.stac_url}/search",
            json={"collections": [COLLECTION], "intersects": search_geometry,
                  "datetime": f"{start}T00:00:00Z/{end}T23:59:59Z", "limit": limit},
        )
        response.raise_for_status()
        content_type = str(response.headers.get("content-type") or "").casefold()
        if "json" not in content_type:
            raise RuntimeError("STAC_NON_JSON_RESPONSE")
        payload = response.json()
        if not isinstance(payload, dict) or not isinstance(payload.get("features"), list):
            raise ValueError("INVALID_STAC_RESPONSE")
        return payload

    def get_scene_metadata(self, scene: EOScene) -> dict[str, Any]:
        return {"provider": scene.provider, "collection": scene.collection,
                "scene_id": scene.scene_id, "datetime": scene.acquisition_datetime,
                "cloud_cover_scene_percent": scene.cloud_cover, "source_url": scene.source_url,
                "processing_baseline": scene.metadata.get("processing_baseline"),
                "processing_baseline_source": scene.metadata.get("processing_baseline_source")}

    def radiometry_profile(self, scene: EOScene) -> dict[str, Any]:
        if scene.collection != COLLECTION:
            raise RuntimeError("RADIOMETRY_METADATA_REQUIRED")
        return sentinel_l2a_radiometry(scene.scene_id, scene.metadata)

    def resolve_assets(self, scene: EOScene) -> dict[str, EOAsset]:
        selected = {key: scene.assets[key] for key in ("B03_10m", "B08_10m", "SCL_20m") if key in scene.assets}
        if not {"B03_10m", "B08_10m"} <= selected.keys():
            raise ValueError("MISSING_REQUIRED_BANDS")
        if any(not _safe_asset_href(asset.href) for asset in selected.values()):
            raise ValueError("UNTRUSTED_ASSET_URL")
        return selected

    def fetch_aoi_window(self, scene: EOScene, aoi: dict) -> RasterWindow:
        if not self.enabled:
            raise RuntimeError("EO_PROVIDER_DISABLED")
        assets = self.resolve_assets(scene)
        uses_s3 = any(asset.href.startswith("s3://") for asset in assets.values())
        options = self.config.rasterio_options() if uses_s3 else {}
        for asset in assets.values():
            if not urlparse(asset.href).path.lower().endswith((".tif", ".tiff", ".jp2")):
                raise RuntimeError("REMOTE_RASTER_FORMAT_NOT_SUPPORTED")
        stage = "RASTERIO_OPEN_B03"

        def record_stage(value: str) -> None:
            nonlocal stage
            stage = value

        try:
            radiometry = self.radiometry_profile(scene)
            mapped_assets = {
                key: ({"href": asset.href, "band": 1, "scale": radiometry["scale"],
                       "offset": radiometry["offset"]}
                      if key != "SCL_20m" else {"href": asset.href, "band": 1,
                                                "scale": 1.0, "offset": 0.0})
                for key, asset in assets.items()
            }
            return read_aoi_window(mapped_assets, aoi,
                                   env_options=options, stage_callback=record_stage)
        except Exception as exc:
            if isinstance(exc, (ValueError, RuntimeError)) and str(exc) in SAFE_RASTER_DOMAIN_ERRORS:
                raise RuntimeError(str(exc)) from None
            code = sanitize_remote_error(exc, stage)["error_code"]
            raise RuntimeError(code) from None
