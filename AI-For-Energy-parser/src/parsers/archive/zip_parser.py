import zipfile
from pathlib import Path

from src.core.enums import AssetFormat
from src.extraction.models import ExtractedDocument, ExtractionWarning
from src.ingestion.models import SourceAsset
from src.parsers.base import BaseParser, ParserInspection


class ZipParser(BaseParser):
    name = "zip"

    def supports(self, asset: SourceAsset) -> bool:
        return asset.detected_format == AssetFormat.ZIP

    def inspect(self, asset: SourceAsset) -> ParserInspection:
        path = Path(asset.stored_path or asset.input_path or "")
        with zipfile.ZipFile(path, "r") as archive:
            names = [x.filename for x in archive.infolist() if not x.is_dir()]
        return ParserInspection(parser_name=self.name, metadata={"file_count": len(names), "files": names[:200]})

    def extract(self, asset: SourceAsset, config: dict | None = None) -> ExtractedDocument:
        doc = ExtractedDocument(asset_id=asset.asset_id, parser_name=self.name)
        doc.metadata.update(self.inspect(asset).metadata)
        doc.warnings.append(
            ExtractionWarning(
                code="ARCHIVE_RECURSIVE_INGEST_REQUIRED",
                message="Archive contents detected; recursive child ingestion will be implemented separately.",
            )
        )
        return doc
