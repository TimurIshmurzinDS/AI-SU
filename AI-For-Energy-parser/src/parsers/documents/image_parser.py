from pathlib import Path
from PIL import Image

from src.core.enums import AssetFormat
from src.extraction.models import ExtractedDocument, ExtractedImage, ExtractionWarning, SourceLocator
from src.ingestion.models import SourceAsset
from src.parsers.base import BaseParser, ParserInspection


FORMATS = {AssetFormat.PNG, AssetFormat.JPEG, AssetFormat.TIFF, AssetFormat.WEBP}


class ImageParser(BaseParser):
    name = "image"

    def supports(self, asset: SourceAsset) -> bool:
        return asset.detected_format in FORMATS

    def inspect(self, asset: SourceAsset) -> ParserInspection:
        path = Path(asset.stored_path or asset.input_path or "")
        with Image.open(path) as image:
            return ParserInspection(
                parser_name=self.name,
                metadata={"width": image.width, "height": image.height, "mode": image.mode, "format": image.format},
            )

    def extract(self, asset: SourceAsset, config: dict | None = None) -> ExtractedDocument:
        path = Path(asset.stored_path or asset.input_path or "")
        with Image.open(path) as image:
            doc = ExtractedDocument(asset_id=asset.asset_id, parser_name=self.name)
            doc.images.append(
                ExtractedImage(
                    stored_path=str(path),
                    locator=SourceLocator(asset_id=asset.asset_id),
                    width=image.width,
                    height=image.height,
                    metadata={"mode": image.mode, "format": image.format},
                )
            )
            doc.warnings.append(
                ExtractionWarning(
                    code="IMAGE_REQUIRES_VISION",
                    message="Image metadata extracted; OCR/vision content extraction is the next fallback stage.",
                )
            )
            return doc
