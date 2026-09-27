from src.extraction.evidence_models import EvidenceUnit
from src.facts.adapters.base import SourceFactAdapter
from src.facts.kazhydromet_water_quality_extractor import (
    KazhydrometWaterQualityExtractor,
)
from src.ingestion.models import SourceAsset


class KazhydrometWaterQualityFactAdapter(SourceFactAdapter):
    """Experimental adapter; production backfill requires sampling acceptance."""

    name = "kazhydromet_water_quality_experimental"
    priority = 110

    def __init__(self):
        self.extractor = KazhydrometWaterQualityExtractor()

    @staticmethod
    def _product(asset: SourceAsset) -> str:
        return str(
            (asset.metadata.get("discovery_metadata") or {}).get("kazhydromet_product")
            or asset.metadata.get("kazhydromet_product")
            or ""
        )

    def supports(self, asset: SourceAsset) -> bool:
        return (
            str(asset.source_name or "").casefold().strip() == "kazhydromet"
            and self._product(asset).startswith("surface_water_quality_")
        )

    def extract(self, asset: SourceAsset, evidence: list[EvidenceUnit]):
        if asset.publication_date is None:
            return []
        if "zhambyl" in str(asset.region_hint or "").casefold():
            return []
        return self.extractor.extract(asset, evidence)
