from datetime import date
from pathlib import Path
from typing import Any

from src.core.config import settings
from src.core.enums import IngestionStatus, SourceOrigin
from src.extraction.store import ExtractedStore
from src.extraction.evidence import EvidenceCollector
from src.extraction.evidence_store import EvidenceStore
from src.ingestion.checksum import calculate_sha256
from src.ingestion.format_detector import FormatDetector
from src.ingestion.models import SourceAsset
from src.ingestion.raw_store import RawStore
from src.parsers.factory import build_default_registry
from src.profiling.profiler import StructuralProfiler
from src.validation.validator import ExtractionValidator


class IngestionService:
    def __init__(self):
        settings.ensure_directories()
        self.format_detector = FormatDetector()
        self.raw_store = RawStore()
        self.extracted_store = ExtractedStore()
        self.evidence_collector = EvidenceCollector()
        self.evidence_store = EvidenceStore()
        self.registry = build_default_registry()
        self.profiler = StructuralProfiler()
        self.validator = ExtractionValidator()

    def inspect_local_file(self, file_path: str | Path) -> dict:
        path = Path(file_path).resolve()

        if not path.exists():
            raise FileNotFoundError(path)

        detected = self.format_detector.detect(path)

        return {
            "path": str(path),
            "filename": path.name,
            "size_bytes": path.stat().st_size,
            "detected_format": detected.format.value,
            "mime_type": detected.mime_type,
            "confidence": detected.confidence,
            "evidence": detected.evidence,
        }

    def ingest_local_file(
        self,
        file_path: str | Path,
        *,
        source_origin: SourceOrigin = SourceOrigin.MANUAL,
        source_name: str | None = None,
        region_hint: str | None = None,
        source_url: str | None = None,
        publication_date: date | None = None,
        extra_metadata: dict[str, Any] | None = None,
    ) -> SourceAsset:
        path = Path(file_path).resolve()

        if not path.exists():
            raise FileNotFoundError(path)

        if not path.is_file():
            raise ValueError(f"Not a file: {path}")

        asset = SourceAsset(
            source_origin=source_origin,
            original_filename=path.name,
            input_path=str(path),
            source_name=source_name,
            source_url=source_url,
            publication_date=publication_date,
            region_hint=region_hint,
            size_bytes=path.stat().st_size,
            status=IngestionStatus.RECEIVED,
            metadata=extra_metadata or {},
        )

        asset.sha256 = calculate_sha256(path)
        detected = self.format_detector.detect(path)

        asset.detected_format = detected.format
        asset.detected_mime = detected.mime_type
        asset.format_confidence = detected.confidence
        asset.metadata["format_detection_evidence"] = detected.evidence
        asset.status = IngestionStatus.DETECTED

        asset = self.raw_store.save(asset)
        asset.status = IngestionStatus.RAW_SAVED
        self.raw_store.write_manifest(asset)

        return asset

    def parse_asset(
        self,
        asset: SourceAsset,
        parser_config: dict | None = None,
    ):
        parser = self.registry.resolve(asset)
        inspection = parser.inspect(asset)
        document = parser.extract(asset, parser_config)

        document.metadata.setdefault(
            "parser_inspection",
            inspection.model_dump(mode="json"),
        )

        extracted_path = self.extracted_store.save(document)

        evidence_units = self.evidence_collector.collect(asset, document)
        evidence_path, evidence_manifest_path, evidence_manifest = self.evidence_store.save(
            asset.asset_id, evidence_units
        )

        asset.status = IngestionStatus.EXTRACTED
        asset.metadata["parser_name"] = parser.name
        asset.metadata["extracted_path"] = str(extracted_path.resolve())
        asset.metadata["evidence_path"] = str(evidence_path.resolve())
        asset.metadata["evidence_manifest_path"] = str(evidence_manifest_path.resolve())
        asset.metadata["evidence_total_units"] = evidence_manifest.total_units
        asset.metadata["evidence_counts"] = evidence_manifest.counts
        self.raw_store.write_manifest(asset)

        return document, inspection, extracted_path

    def profile_document(self, document):
        profile = self.profiler.profile(document)
        profile_path = self.profiler.save(profile)
        return profile, profile_path

    def ingest_and_parse(
        self,
        file_path: str | Path,
        *,
        source_origin: SourceOrigin = SourceOrigin.MANUAL,
        source_name: str | None = None,
        region_hint: str | None = None,
        source_url: str | None = None,
        publication_date: date | None = None,
        extra_metadata: dict[str, Any] | None = None,
        parser_config: dict | None = None,
    ):
        asset = self.ingest_local_file(
            file_path,
            source_origin=source_origin,
            source_name=source_name,
            region_hint=region_hint,
            source_url=source_url,
            publication_date=publication_date,
            extra_metadata=extra_metadata,
        )

        document, inspection, extracted_path = self.parse_asset(
            asset,
            parser_config=parser_config,
        )

        profile, profile_path = self.profile_document(document)
        validation = self.validator.validate(document)

        asset.status = IngestionStatus.PROFILED
        asset.metadata["profile_path"] = str(profile_path.resolve())
        asset.metadata["schema_fingerprint"] = profile.schema_fingerprint
        asset.metadata["extraction_valid"] = validation.valid
        asset.metadata["validation_issues"] = [
            issue.model_dump()
            for issue in validation.issues
        ]
        self.raw_store.write_manifest(asset)

        return {
            "asset": asset,
            "document": document,
            "inspection": inspection,
            "extracted_path": extracted_path,
            "profile": profile,
            "profile_path": profile_path,
            "validation": validation,
        }
