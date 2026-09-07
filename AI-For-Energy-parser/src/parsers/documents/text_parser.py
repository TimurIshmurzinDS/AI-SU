from pathlib import Path
from charset_normalizer import from_bytes

from src.core.enums import AssetFormat
from src.extraction.models import ExtractedDocument, SourceLocator, TextBlock
from src.ingestion.models import SourceAsset
from src.parsers.base import BaseParser, ParserInspection


class TextParser(BaseParser):
    name = "text"

    def supports(self, asset: SourceAsset) -> bool:
        return asset.detected_format == AssetFormat.TXT

    def _encoding(self, path: Path) -> str:
        match = from_bytes(path.read_bytes()[:200000]).best()
        return match.encoding if match and match.encoding else "utf-8"

    def inspect(self, asset: SourceAsset) -> ParserInspection:
        path = Path(asset.stored_path or asset.input_path or "")
        encoding = self._encoding(path)
        text = path.read_text(encoding=encoding, errors="replace")
        return ParserInspection(
            parser_name=self.name,
            metadata={"encoding": encoding, "line_count": len(text.splitlines()), "char_count": len(text)},
        )

    def extract(self, asset: SourceAsset, config: dict | None = None) -> ExtractedDocument:
        path = Path(asset.stored_path or asset.input_path or "")
        encoding = self._encoding(path)
        text = path.read_text(encoding=encoding, errors="replace")
        doc = ExtractedDocument(asset_id=asset.asset_id, parser_name=self.name, metadata={"encoding": encoding})

        for index, block in enumerate(filter(None, (x.strip() for x in text.split("\n\n"))), start=1):
            doc.text_blocks.append(
                TextBlock(
                    text=block,
                    locator=SourceLocator(asset_id=asset.asset_id),
                    metadata={"paragraph_index": index},
                )
            )
        return doc
