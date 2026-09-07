from src.domain.kazhydromet.product import (
    is_kazhydromet_hydrology_asset,
)
from src.extraction.evidence_models import EvidenceUnit
from src.facts.adapters.base import SourceFactAdapter
from src.facts.kazhydromet_table_extractor import (
    KazhydrometTableFactExtractor,
)
from src.facts.kazhydromet_ocr_extractor import (
    KazhydrometOCRFactExtractor,
)
from src.ingestion.models import SourceAsset


class KazhydrometFactAdapter(
    SourceFactAdapter
):
    name = "kazhydromet"
    priority = 100

    def __init__(self):
        self.table_extractor = (
            KazhydrometTableFactExtractor()
        )
        self.ocr_extractor = (
            KazhydrometOCRFactExtractor()
        )

    def supports(
        self,
        asset: SourceAsset,
    ) -> bool:
        return (
            bool(asset.source_name)
            and asset.source_name
            .casefold()
            .strip()
            == "kazhydromet"
            and is_kazhydromet_hydrology_asset(asset)
        )

    def extract(
        self,
        asset: SourceAsset,
        evidence: list[EvidenceUnit],
    ):
        if asset.publication_date is None:
            return []

        structured = (
            self.table_extractor.extract(
                asset,
                evidence,
            )
        )

        if structured:
            return structured

        return (
            self.ocr_extractor.extract(
                asset,
                evidence,
            )
        )
