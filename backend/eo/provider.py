"""Bounded, provider-independent EO discovery and AOI raster access."""
from __future__ import annotations

from datetime import datetime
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
    return EOScene(
        provider="copernicus_dataspace", collection=item.get("collection", COLLECTION),
        scene_id=item["id"], acquisition_datetime=properties["datetime"],
        bbox=tuple(float(v) for v in bbox), geometry=item["geometry"],
        cloud_cover=properties.get("eo:cloud_cover"), assets=assets,
        source_url=self_link or f"{STAC_URL}/collections/{COLLECTION}/items/{item['id']}",
        metadata={"platform": properties.get("platform"), "processing_level": properties.get("processing:level")},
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
        response = self.client.post(
            f"{self.config.stac_url}/search",
            json={"collections": [COLLECTION], "intersects": aoi,
                  "datetime": f"{start}T00:00:00Z/{end}T23:59:59Z", "limit": limit},
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict) or not isinstance(payload.get("features"), list):
            raise ValueError("INVALID_STAC_RESPONSE")
        return payload

    def get_scene_metadata(self, scene: EOScene) -> dict[str, Any]:
        return {"provider": scene.provider, "collection": scene.collection,
                "scene_id": scene.scene_id, "datetime": scene.acquisition_datetime,
                "cloud_cover_scene_percent": scene.cloud_cover, "source_url": scene.source_url}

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
            return read_aoi_window({key: asset.href for key, asset in assets.items()}, aoi,
                                   env_options=options, stage_callback=record_stage)
        except Exception as exc:
            if isinstance(exc, (ValueError, RuntimeError)) and str(exc) in SAFE_RASTER_DOMAIN_ERRORS:
                raise RuntimeError(str(exc)) from None
            code = sanitize_remote_error(exc, stage)["error_code"]
            raise RuntimeError(code) from None
