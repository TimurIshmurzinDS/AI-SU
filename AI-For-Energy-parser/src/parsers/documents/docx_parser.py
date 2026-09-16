from __future__ import annotations

from pathlib import Path
from zipfile import ZipFile

from lxml import etree

from src.core.enums import AssetFormat
from src.extraction.models import (
    ExtractedDocument,
    ExtractedTable,
    ExtractedValue,
    SourceLocator,
    TextBlock,
)
from src.ingestion.models import SourceAsset
from src.parsers.base import BaseParser, ParserInspection


W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _text(node) -> str:
    return " ".join(
        "".join(node.itertext()).replace("\xa0", " ").split()
    )


class DOCXParser(BaseParser):
    name = "docx"

    def supports(self, asset: SourceAsset) -> bool:
        return asset.detected_format == AssetFormat.DOCX

    def _root(self, asset: SourceAsset):
        path = Path(asset.stored_path or asset.input_path or "")
        with ZipFile(path) as archive:
            return etree.fromstring(archive.read("word/document.xml"))

    def inspect(self, asset: SourceAsset) -> ParserInspection:
        root = self._root(asset)
        return ParserInspection(
            parser_name=self.name,
            metadata={
                "paragraph_count": len(root.findall(f".//{W}p")),
                "table_count": len(root.findall(f".//{W}tbl")),
            },
        )

    def extract(self, asset: SourceAsset, config: dict | None = None) -> ExtractedDocument:
        root = self._root(asset)
        doc = ExtractedDocument(asset_id=asset.asset_id, parser_name=self.name)

        for index, paragraph in enumerate(root.findall(f".//{W}body/{W}p"), start=1):
            value = _text(paragraph)
            if value:
                doc.text_blocks.append(
                    TextBlock(
                        text=value,
                        locator=SourceLocator(asset_id=asset.asset_id),
                        metadata={"paragraph": index},
                    )
                )

        for table_index, table_node in enumerate(root.findall(f".//{W}tbl"), start=1):
            raw_rows = []
            for row_node in table_node.findall(f"./{W}tr"):
                row = []
                for cell in row_node.findall(f"./{W}tc"):
                    value = _text(cell)
                    span_node = cell.find(f"./{W}tcPr/{W}gridSpan")
                    span = int(span_node.get(f"{W}val", "1")) if span_node is not None else 1
                    row.append(value)
                    row.extend([""] * (max(1, span) - 1))
                raw_rows.append(row)

            if not raw_rows:
                continue
            width = max(len(row) for row in raw_rows)
            columns = [
                raw_rows[0][index].strip() if index < len(raw_rows[0]) and raw_rows[0][index].strip()
                else f"column_{index + 1}"
                for index in range(width)
            ]
            table_id = f"{asset.asset_id}:docx:{table_index}"
            table = ExtractedTable(
                table_id=table_id,
                name=f"DOCX table {table_index}",
                columns=columns,
                locator=SourceLocator(asset_id=asset.asset_id, table_id=table_id),
                metadata={"extraction_method": "docx_xml"},
            )
            for row_index, raw_row in enumerate(raw_rows[1:], start=2):
                table.rows.append(
                    [
                        ExtractedValue(
                            raw_value=raw_row[column_index] if column_index < len(raw_row) else None,
                            locator=SourceLocator(
                                asset_id=asset.asset_id,
                                row=row_index,
                                column=columns[column_index],
                                table_id=table_id,
                            ),
                        )
                        for column_index in range(width)
                    ]
                )
            doc.tables.append(table)
        return doc
