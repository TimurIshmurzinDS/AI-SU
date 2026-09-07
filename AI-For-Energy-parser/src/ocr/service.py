from __future__ import annotations

from collections import Counter

from src.extraction.evidence_store import EvidenceStore
from src.facts.text_quality import TextQualityAnalyzer
from src.ocr.evidence import OCREvidenceExtractor
from src.ocr.models import OCRConfig
from src.storage.catalog import AssetCatalog


TEXT_KINDS = {
    "text_block",
    "ocr_text_block",
    "reconstructed_text_block",
}
STRUCTURED_KINDS = {
    "table_row",
    "record",
    "spatial_feature",
}


def should_ocr_evidence(units) -> tuple[bool, str, dict]:
    """Return deterministic OCR decision from already extracted evidence."""
    counts = Counter(unit.kind for unit in units)

    if counts.get("ocr_text_block", 0) > 0:
        return False, "ocr_evidence_already_present", dict(counts)

    native_text_chars = sum(
        len((unit.text or "").strip())
        for unit in units
        if unit.kind == "text_block"
    )

    has_structured = any(counts.get(kind, 0) > 0 for kind in STRUCTURED_KINDS)
    has_images = counts.get("image", 0) > 0

    if has_images and native_text_chars == 0 and not has_structured:
        return True, "image_only_or_no_usable_native_text", dict(counts)

    quality = TextQualityAnalyzer().analyze(list(units))
    if quality.get("ocr_recommended"):
        return True, "native_text_quality_requires_ocr", {
            **dict(counts),
            "text_quality": quality,
        }

    return False, "native_extraction_sufficient", {
        **dict(counts),
        "native_text_chars": native_text_chars,
        "text_quality": quality,
    }


class OCRService:
    def __init__(self):
        self.catalog = AssetCatalog()
        self.evidence = EvidenceStore()
        self.extractor = OCREvidenceExtractor(self.evidence)

    def needs_ocr(self, asset_id: str) -> tuple[bool, str, dict]:
        # Ensure the asset exists before consulting derived artifacts.
        self.catalog.find_asset(asset_id)
        units = self.evidence.load(asset_id)
        return should_ocr_evidence(units)

    def process_asset(
        self,
        asset_id: str,
        *,
        languages: list[str] | None = None,
        dpi: int = 300,
    ):
        asset = self.catalog.find_asset(asset_id)
        config = OCRConfig(
            languages=languages or ["kaz", "rus", "eng"],
            dpi=dpi,
            full=True,
        )
        return self.extractor.extract(asset, config=config)

    def process_assets(
        self,
        asset_ids: list[str],
        *,
        languages: list[str] | None = None,
        dpi: int = 300,
        only_if_needed: bool = True,
    ):
        results = []

        for asset_id in asset_ids:
            asset = self.catalog.find_asset(asset_id)
            try:
                needed, reason, evidence_stats = self.needs_ocr(asset_id)
                if only_if_needed and not needed:
                    results.append(
                        {
                            "status": "skipped",
                            "asset_id": asset_id,
                            "date": asset.publication_date.isoformat() if asset.publication_date else "",
                            "region": asset.region_hint or "",
                            "ocr_units": 0,
                            "pages": 0,
                            "languages": "",
                            "reason": reason,
                            "evidence_stats": evidence_stats,
                            "error": "",
                        }
                    )
                    continue

                generated, manifest = self.process_asset(
                    asset_id,
                    languages=languages,
                    dpi=dpi,
                )
                results.append(
                    {
                        "status": "ok",
                        "asset_id": asset_id,
                        "date": asset.publication_date.isoformat() if asset.publication_date else "",
                        "region": asset.region_hint or "",
                        "ocr_units": len(generated),
                        "pages": len(manifest.get("page_stats", [])),
                        "languages": "+".join(manifest.get("languages", [])),
                        "reason": reason,
                        "evidence_stats": evidence_stats,
                        "error": "",
                    }
                )
            except Exception as exc:
                results.append(
                    {
                        "status": "failed",
                        "asset_id": asset_id,
                        "date": asset.publication_date.isoformat() if asset.publication_date else "",
                        "region": asset.region_hint or "",
                        "ocr_units": 0,
                        "pages": 0,
                        "languages": "",
                        "reason": "",
                        "evidence_stats": {},
                        "error": f"{type(exc).__name__}: {exc}",
                    }
                )

        return results

    def process_source(
        self,
        source_name: str,
        *,
        languages: list[str] | None = None,
        dpi: int = 300,
    ):
        # Keep the legacy debug command behavior, but route it through the
        # selected-asset implementation so the decision logic stays in one place.
        asset_ids = [
            asset.asset_id
            for asset in self.catalog.find_by_source(source_name)
        ]
        return self.process_assets(
            asset_ids,
            languages=languages,
            dpi=dpi,
            only_if_needed=False,
        )
