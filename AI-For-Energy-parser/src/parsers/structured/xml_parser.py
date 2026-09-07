from pathlib import Path
from lxml import etree

from src.core.enums import AssetFormat
from src.extraction.models import ExtractedDocument, ExtractedValue, RecordGroup, SourceLocator
from src.ingestion.models import SourceAsset
from src.parsers.base import BaseParser, ParserInspection


class XMLParser(BaseParser):
    name = "xml"

    def supports(self, asset: SourceAsset) -> bool:
        return asset.detected_format == AssetFormat.XML

    def inspect(self, asset: SourceAsset) -> ParserInspection:
        path = Path(asset.stored_path or asset.input_path or "")
        tree = etree.parse(str(path))
        root = tree.getroot()
        return ParserInspection(
            parser_name=self.name,
            metadata={"root_tag": root.tag, "child_count": len(root), "namespaces": root.nsmap},
        )

    def extract(self, asset: SourceAsset, config: dict | None = None) -> ExtractedDocument:
        path = Path(asset.stored_path or asset.input_path or "")
        tree = etree.parse(str(path))
        root = tree.getroot()
        max_rows = (config or {}).get("max_rows")
        records = []

        for element in root.iter():
            if len(element) != 0:
                continue
            if max_rows is not None and len(records) >= int(max_rows):
                break
            xpath = tree.getpath(element)
            record = {
                "tag": ExtractedValue(
                    raw_value=etree.QName(element).localname,
                    locator=SourceLocator(asset_id=asset.asset_id, xpath=xpath),
                ),
                "text": ExtractedValue(
                    raw_value=(element.text or "").strip(),
                    locator=SourceLocator(asset_id=asset.asset_id, xpath=xpath),
                ),
            }
            for key, value in element.attrib.items():
                record[f"@{key}"] = ExtractedValue(
                    raw_value=value,
                    locator=SourceLocator(asset_id=asset.asset_id, xpath=xpath),
                )
            records.append(record)

        doc = ExtractedDocument(asset_id=asset.asset_id, parser_name=self.name)
        doc.metadata["namespaces"] = root.nsmap
        doc.record_groups.append(
            RecordGroup(
                name=etree.QName(root).localname,
                records=records,
                locator=SourceLocator(asset_id=asset.asset_id, xpath=tree.getpath(root)),
            )
        )
        return doc
