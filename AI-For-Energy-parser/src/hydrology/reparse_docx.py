from __future__ import annotations

from datetime import date

from src.core.enums import AssetFormat, IngestionStatus
from src.ingestion.service import IngestionService
from src.sources.temporal_window import clamp_to_current_window
from src.storage.catalog import AssetCatalog


def run() -> dict[str, int]:
    start, end = clamp_to_current_window(None, None)
    assets = [
        asset
        for asset in AssetCatalog().find_by_source("kazhydromet")
        if asset.publication_date is not None
        and start <= asset.publication_date <= end
        and str(asset.region_hint or "").casefold().strip() in {"almaty", "jetisu"}
        and asset.detected_format == AssetFormat.ZIP
        and (
            asset.original_filename.casefold().endswith(".docx")
            or "wordprocessingml" in str(asset.detected_mime or "").casefold()
        )
    ]
    service = IngestionService()
    parsed = failed = 0
    for index, asset in enumerate(assets, start=1):
        try:
            asset.detected_format = AssetFormat.DOCX
            document, _inspection, _path = service.parse_asset(asset)
            profile, profile_path = service.profile_document(document)
            validation = service.validator.validate(document)
            asset.status = IngestionStatus.PROFILED
            asset.metadata["profile_path"] = str(profile_path.resolve())
            asset.metadata["schema_fingerprint"] = profile.schema_fingerprint
            asset.metadata["extraction_valid"] = validation.valid
            asset.metadata["validation_issues"] = [
                issue.model_dump() for issue in validation.issues
            ]
            asset.metadata["format_repair"] = "docx_previously_classified_as_zip"
            service.raw_store.write_manifest(asset)
            parsed += 1
        except Exception as exc:
            failed += 1
            print(f"[DOCX REPARSE FAILED] {asset.asset_id}: {type(exc).__name__}: {exc}")
        if index % 10 == 0 or index == len(assets):
            print(f"[DOCX REPARSE] {index}/{len(assets)} parsed={parsed} failed={failed}")
    return {"selected": len(assets), "parsed": parsed, "failed": failed}


if __name__ == "__main__":
    print(run())
