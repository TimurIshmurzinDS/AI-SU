"""One truthful source inventory over existing Raw/Bronze SourceAssets."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from src.storage.catalog import AssetCatalog

REGISTRY_PATH = Path(__file__).with_name("registry.json")
ASSET_NAMES = {
    "kegoc": {"kegoc"},
    "data_egov": {"data_egov_water", "data-egov-water"},
    "samruk_energy": {"samruk-energy-hydro"},
    "korem": {"korem-hydro-auctions"},
    "global_hydropower_tracker": {"gem-hydropower", "Global Hydropower Tracker"},
    "iha_outlook": {"iha-outlook-2025"},
    "hydrolakes": {"HydroLAKES"},
    "hydrorivers": {"HydroRIVERS"},
    "hydrobasins": {"HydroBASINS"},
    "osm_eo_hydro": {"OpenStreetMap Ile-Balkhash EO geometries"},
    "geonames": {"geonames-kazakhstan-hydro"},
    "nisvr": {"NISVR", "nisvr"},
    "copernicus": {"Copernicus Data Space", "Copernicus Data Space EO derived", "copernicus"},
}


class SourceRegistry:
    def __init__(self, catalog: AssetCatalog | None = None):
        self.catalog = catalog or AssetCatalog()

    def list_sources(self) -> list[dict[str, Any]]:
        definitions = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
        source_ids = [str(item.get("source_id") or "") for item in definitions]
        if not all(source_ids) or len(source_ids) != len(set(source_ids)):
            raise ValueError("Source registry requires unique, non-empty source_id values")
        assets = list(self.catalog.iter_assets())
        results = []
        for definition in definitions:
            item = dict(definition)
            names = {item["source_id"], item["name"], *ASSET_NAMES.get(item["source_id"], set())}
            wanted = {name.casefold() for name in names}
            matched = [asset for asset in assets if (
                (asset.source_name or "").casefold() in wanted
                or str((getattr(asset, "metadata", {}).get("discovery_metadata") or {}).get("source_profile") or "").casefold()
                in wanted
            )]
            last = max((asset.retrieved_at for asset in matched), default=None)
            declared_status = str(item.get("declared_status") or "").upper()
            if declared_status == "EXCLUDED":
                status = "EXCLUDED"
            elif declared_status == "BLOCKED":
                status = "BLOCKED"
            elif not item["enabled"]:
                status = "DISABLED"
            else:
                # Raw presence is acquisition evidence, not end-to-end
                # readiness. The application inventory promotes this status
                # only after normalized/canonical/DWH/GIS requirements pass.
                status = "RAW_ONLY" if matched else "NEVER_RUN"
            item.update({
                "last_attempt": last.isoformat() if last else None,
                "last_success": last.isoformat() if last else None,
                "status": status,
                "asset_count": len(matched),
                "record_count": None,
                "version": None,
                "license_usage_note": None,
            })
            results.append(item)
        return results
