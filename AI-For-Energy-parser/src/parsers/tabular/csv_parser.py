import csv
from pathlib import Path
from charset_normalizer import from_bytes

from src.core.enums import AssetFormat
from src.extraction.models import ExtractedDocument, ExtractedTable, ExtractedValue, SourceLocator
from src.ingestion.models import SourceAsset
from src.parsers.base import BaseParser, ParserInspection


class CSVParser(BaseParser):
    name = "csv"

    def supports(self, asset: SourceAsset) -> bool:
        return asset.detected_format in {AssetFormat.CSV, AssetFormat.TSV}

    def _encoding(self, path: Path) -> str:
        match = from_bytes(path.read_bytes()[:200000]).best()
        return match.encoding if match and match.encoding else "utf-8"

    def _delimiter(self, sample: str, fallback: str) -> str:
        try:
            return csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
        except csv.Error:
            return fallback

    def inspect(self, asset: SourceAsset) -> ParserInspection:
        path = Path(asset.stored_path or asset.input_path or "")
        encoding = self._encoding(path)
        sample = path.read_text(encoding=encoding, errors="replace")[:20000]
        fallback = "\t" if asset.detected_format == AssetFormat.TSV else ","
        return ParserInspection(
            parser_name=self.name,
            metadata={"encoding": encoding, "delimiter": self._delimiter(sample, fallback)},
        )

    def extract(self, asset: SourceAsset, config: dict | None = None) -> ExtractedDocument:
        config = config or {}
        path = Path(asset.stored_path or asset.input_path or "")
        encoding = config.get("encoding") or self._encoding(path)
        sample = path.read_text(encoding=encoding, errors="replace")[:20000]
        fallback = "\t" if asset.detected_format == AssetFormat.TSV else ","
        delimiter = config.get("delimiter") or self._delimiter(sample, fallback)
        max_rows = config.get("max_rows")

        doc = ExtractedDocument(
            asset_id=asset.asset_id,
            parser_name=self.name,
            metadata={"encoding": encoding, "delimiter": delimiter},
        )
        table_id = f"{asset.asset_id}:table_1"

        with path.open("r", encoding=encoding, errors="replace", newline="") as handle:
            reader = csv.reader(handle, delimiter=delimiter)
            try:
                columns = [str(v).strip() or f"column_{i+1}" for i, v in enumerate(next(reader))]
            except StopIteration:
                columns = []

            table = ExtractedTable(
                table_id=table_id,
                name=path.name,
                columns=columns,
                locator=SourceLocator(asset_id=asset.asset_id, table_id=table_id),
            )

            for file_row, values in enumerate(reader, start=2):
                if max_rows is not None and len(table.rows) >= int(max_rows):
                    break
                row = []
                for idx, raw in enumerate(values):
                    column = columns[idx] if idx < len(columns) else f"column_{idx+1}"
                    row.append(
                        ExtractedValue(
                            raw_value=raw,
                            locator=SourceLocator(
                                asset_id=asset.asset_id,
                                row=file_row,
                                column=column,
                                table_id=table_id,
                            ),
                        )
                    )
                table.rows.append(row)

        doc.tables.append(table)
        return doc
