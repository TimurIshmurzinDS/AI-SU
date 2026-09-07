from pathlib import Path
from typing import Any
from openpyxl import load_workbook

from src.core.enums import AssetFormat
from src.extraction.models import ExtractedDocument, ExtractedTable, ExtractedValue, SourceLocator
from src.ingestion.models import SourceAsset
from src.parsers.base import BaseParser, ParserInspection


def _header(value: Any, index: int) -> str:
    text = "" if value is None else str(value).strip()
    return text or f"column_{index + 1}"


class ExcelParser(BaseParser):
    name = "excel"

    def supports(self, asset: SourceAsset) -> bool:
        return asset.detected_format in {AssetFormat.XLSX, AssetFormat.XLS}

    def inspect(self, asset: SourceAsset) -> ParserInspection:
        path = Path(asset.stored_path or asset.input_path or "")
        if asset.detected_format == AssetFormat.XLS:
            import pandas as pd
            book = pd.ExcelFile(path, engine="xlrd")
            return ParserInspection(
                parser_name=self.name,
                metadata={"sheets": [{"name": name} for name in book.sheet_names]},
            )

        wb = load_workbook(path, read_only=True, data_only=False)
        sheets = [
            {
                "name": ws.title,
                "max_row": ws.max_row,
                "max_column": ws.max_column,
                "sheet_state": ws.sheet_state,
            }
            for ws in wb.worksheets
        ]
        wb.close()
        return ParserInspection(parser_name=self.name, metadata={"sheets": sheets})

    def extract(self, asset: SourceAsset, config: dict | None = None) -> ExtractedDocument:
        config = config or {}
        path = Path(asset.stored_path or asset.input_path or "")

        if asset.detected_format == AssetFormat.XLS:
            return self._extract_xls(asset, path, config)

        wb = load_workbook(path, read_only=True, data_only=config.get("data_only", True))
        doc = ExtractedDocument(asset_id=asset.asset_id, parser_name=self.name)
        doc.metadata["sheet_names"] = wb.sheetnames

        selected = config.get("sheet")
        sheet_names = [selected] if selected else wb.sheetnames
        header_row = int(config.get("header_row", 1))
        max_rows = config.get("max_rows")

        for sheet_name in sheet_names:
            if sheet_name not in wb.sheetnames:
                raise ValueError(f"Sheet not found: {sheet_name}")

            ws = wb[sheet_name]
            header_cells = next(ws.iter_rows(min_row=header_row, max_row=header_row))
            columns = [_header(cell.value, i) for i, cell in enumerate(header_cells)]
            table_id = f"{asset.asset_id}:{sheet_name}"

            table = ExtractedTable(
                table_id=table_id,
                name=sheet_name,
                columns=columns,
                locator=SourceLocator(asset_id=asset.asset_id, sheet=sheet_name, table_id=table_id),
                metadata={
                    "header_row": header_row,
                    "max_row": ws.max_row,
                    "max_column": ws.max_column,
                },
            )

            for excel_row, values in enumerate(
                ws.iter_rows(min_row=header_row + 1, values_only=True),
                start=header_row + 1,
            ):
                if max_rows is not None and len(table.rows) >= int(max_rows):
                    break
                if all(value is None for value in values):
                    continue

                row = []
                for idx, raw in enumerate(values):
                    column = columns[idx] if idx < len(columns) else f"column_{idx+1}"
                    row.append(
                        ExtractedValue(
                            raw_value=raw,
                            locator=SourceLocator(
                                asset_id=asset.asset_id,
                                sheet=sheet_name,
                                row=excel_row,
                                column=column,
                                table_id=table_id,
                            ),
                        )
                    )
                table.rows.append(row)

            table.metadata["extracted_rows"] = len(table.rows)
            doc.tables.append(table)

        wb.close()
        return doc

    def _extract_xls(self, asset: SourceAsset, path: Path, config: dict) -> ExtractedDocument:
        import pandas as pd

        doc = ExtractedDocument(asset_id=asset.asset_id, parser_name=self.name)
        book = pd.ExcelFile(path, engine="xlrd")
        selected = config.get("sheet")
        sheet_names = [selected] if selected else book.sheet_names
        max_rows = config.get("max_rows")

        for sheet_name in sheet_names:
            df = pd.read_excel(
                book,
                sheet_name=sheet_name,
                header=int(config.get("header_row", 1)) - 1,
                nrows=int(max_rows) if max_rows else None,
            )
            columns = [str(c) for c in df.columns]
            table_id = f"{asset.asset_id}:{sheet_name}"
            table = ExtractedTable(
                table_id=table_id,
                name=sheet_name,
                columns=columns,
                locator=SourceLocator(asset_id=asset.asset_id, sheet=sheet_name, table_id=table_id),
            )

            for idx, values in df.iterrows():
                row = []
                for column in columns:
                    raw = values[column]
                    if pd.isna(raw):
                        raw = None
                    row.append(
                        ExtractedValue(
                            raw_value=raw,
                            locator=SourceLocator(
                                asset_id=asset.asset_id,
                                sheet=sheet_name,
                                row=int(idx) + 2,
                                column=column,
                                table_id=table_id,
                            ),
                        )
                    )
                table.rows.append(row)
            doc.tables.append(table)

        return doc
