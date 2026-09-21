from __future__ import annotations

from src.ingestion.models import SourceAsset


HYDROLOGY_PRODUCTS = {
    "",
    "hydrology",
    "hydrology_daily",
    # Official daily DOCX tables use the same river/station/Q/H schema as the
    # legacy hydrology adapter.  The connector previously discovered them but
    # the product discriminator incorrectly forced the generic fact extractor.
    "mountain_rivers_hydrometeorology",
}


def get_kazhydromet_product(asset: SourceAsset) -> str:
    """
    Return the source-product discriminator saved by AutomaticHarvester.

    Legacy Kazhydromet assets predate the discriminator and intentionally
    return an empty string so the old hydrology pipeline remains compatible.
    """
    metadata = asset.metadata or {}
    discovery = metadata.get("discovery_metadata") or {}
    if not isinstance(discovery, dict):
        discovery = {}

    raw = (
        metadata.get("kazhydromet_product")
        or discovery.get("kazhydromet_product")
        or ""
    )
    return str(raw).strip().casefold()


def is_kazhydromet_hydrology_asset(asset: SourceAsset) -> bool:
    return get_kazhydromet_product(asset) in HYDROLOGY_PRODUCTS
