from __future__ import annotations

from pathlib import Path
from typing import Any

import pymupdf

# PyMuPDF Layout is optional at import time. When installed it hooks into
# PyMuPDF and improves layout-aware table detection.
LAYOUT_AVAILABLE = False
try:
    import pymupdf.layout  # noqa: F401
    LAYOUT_AVAILABLE = True
except Exception:
    LAYOUT_AVAILABLE = False

from src.core.enums import AssetFormat
from src.extraction.models import (
    ExtractedDocument,
    ExtractedImage,
    ExtractedTable,
    ExtractedValue,
    ExtractionWarning,
    SourceLocator,
    TextBlock,
)
from src.ingestion.models import SourceAsset
from src.parsers.base import BaseParser, ParserInspection


def _clean_cell(value: Any) -> Any:
    if value is None:
        return None

    if isinstance(value, str):
        return value.replace("\r", "\n").strip()

    return value


def _header_name(value: Any, index: int) -> str:
    text = "" if value is None else str(value).strip()

    if not text:
        return f"column_{index + 1}"

    return text


class PDFParser(BaseParser):
    name = "pdf"

    def supports(self, asset: SourceAsset) -> bool:
        return asset.detected_format == AssetFormat.PDF

    def inspect(self, asset: SourceAsset) -> ParserInspection:
        path = Path(asset.stored_path or asset.input_path or "")
        doc = pymupdf.open(path)

        text_chars = sum(
            len(page.get_text("text") or "")
            for page in doc
        )

        image_count = sum(
            len(page.get_images(full=True))
            for page in doc
        )

        metadata = dict(doc.metadata or {})

        metadata.update(
            {
                "page_count": doc.page_count,
                "text_chars": text_chars,
                "image_count": image_count,
                "likely_scan": (
                    text_chars
                    < max(100, doc.page_count * 25)
                ),
                "pymupdf_version": getattr(
                    pymupdf,
                    "__version__",
                    None,
                ),
                "layout_available": LAYOUT_AVAILABLE,
            }
        )

        doc.close()

        return ParserInspection(
            parser_name=self.name,
            metadata=metadata,
        )

    def extract(
        self,
        asset: SourceAsset,
        config: dict | None = None,
    ) -> ExtractedDocument:
        config = config or {}

        path = Path(
            asset.stored_path
            or asset.input_path
            or ""
        )

        pdf = pymupdf.open(path)

        document = ExtractedDocument(
            asset_id=asset.asset_id,
            parser_name=self.name,
            metadata={
                "page_count": pdf.page_count,
                "layout_available": LAYOUT_AVAILABLE,
                **(pdf.metadata or {}),
            },
        )

        total_chars = 0
        native_tables_total = 0
        fallback_tables_total = 0
        table_detection_skipped_pages = 0

        for page_idx, page in enumerate(
            pdf,
            start=1,
        ):
            blocks = page.get_text("blocks")

            for block_idx, block in enumerate(
                blocks,
                start=1,
            ):
                (
                    x0,
                    y0,
                    x1,
                    y1,
                    text,
                    *_
                ) = block

                text = (
                    text
                    or ""
                ).strip()

                if not text:
                    continue

                total_chars += len(text)

                document.text_blocks.append(
                    TextBlock(
                        text=text,
                        locator=SourceLocator(
                            asset_id=asset.asset_id,
                            page=page_idx,
                            bbox=[
                                float(x0),
                                float(y0),
                                float(x1),
                                float(y1),
                            ],
                        ),
                        metadata={
                            "block_index":
                            block_idx
                        },
                    )
                )

            # Dense vector schematics can contain thousands of independent
            # labels. Table detection on such a page is both misleading and
            # extremely expensive; preserve the text blocks as topology
            # evidence and skip only table reconstruction.
            skip_table_detection = bool(config.get("skip_tables")) or len(blocks) > 500
            page_tables = [] if skip_table_detection else self._find_tables(
                page,
                asset_id=asset.asset_id,
                page_idx=page_idx,
                document=document,
            )
            if skip_table_detection:
                table_detection_skipped_pages += 1

            if page_tables:
                native_tables_total += len(
                    page_tables
                )

                document.tables.extend(
                    page_tables
                )
            elif not skip_table_detection:
                fallback = (
                    self._pdfplumber_fallback(
                        path=path,
                        page_index=page_idx - 1,
                        page_number=page_idx,
                        asset_id=asset.asset_id,
                        document=document,
                    )
                )

                fallback_tables_total += len(
                    fallback
                )

                document.tables.extend(
                    fallback
                )

            for image_idx, image in enumerate(
                page.get_images(full=True),
                start=1,
            ):
                document.images.append(
                    ExtractedImage(
                        locator=SourceLocator(
                            asset_id=asset.asset_id,
                            page=page_idx,
                        ),
                        metadata={
                            "page_image_index":
                            image_idx,

                            "xref":
                            image[0],
                        },
                    )
                )

        document.metadata[
            "native_tables_total"
        ] = native_tables_total

        document.metadata[
            "fallback_tables_total"
        ] = fallback_tables_total
        document.metadata["table_detection_skipped_pages"] = (
            table_detection_skipped_pages
        )

        if table_detection_skipped_pages:
            document.warnings.append(
                ExtractionWarning(
                    code="PDF_DENSE_SCHEMATIC_TABLES_SKIPPED",
                    message=(
                        "Table reconstruction was skipped on dense vector pages; "
                        "text blocks were preserved as source evidence."
                    ),
                )
            )

        if (
            total_chars
            < max(
                100,
                pdf.page_count * 25,
            )
        ):
            document.warnings.append(
                ExtractionWarning(
                    code="PDF_LIKELY_SCAN",
                    message=(
                        "PDF has very little "
                        "extractable text; "
                        "OCR/vision fallback "
                        "will be required."
                    ),
                )
            )

        if (
            not document.tables
            and total_chars > 500
            and not table_detection_skipped_pages
        ):
            document.warnings.append(
                ExtractionWarning(
                    code=(
                        "PDF_TEXT_PRESENT_"
                        "BUT_NO_TABLES"
                    ),
                    message=(
                        "The PDF contains a "
                        "substantial text layer "
                        "but no tables were "
                        "reconstructed. "
                        "A document-specific "
                        "layout/OCR fallback "
                        "may be required."
                    ),
                )
            )

        pdf.close()

        return document

    def _find_tables(
        self,
        page,
        *,
        asset_id: str,
        page_idx: int,
        document: ExtractedDocument,
    ) -> list[ExtractedTable]:
        """
        Try current PyMuPDF layout-aware detection first and gracefully fall
        back across PyMuPDF API versions.
        """
        table_finder = None

        attempts = [
            {
                "use_layout": True,
                "refine": True,
                "union": True,
            },
            {
                "use_layout": True,
            },
            {},
        ]

        last_error = None

        for kwargs in attempts:
            try:
                table_finder = (
                    page.find_tables(
                        **kwargs
                    )
                )
                break
            except TypeError:
                # Older PyMuPDF: unsupported new keyword.
                continue
            except Exception as exc:
                last_error = exc
                continue

        if table_finder is None:
            if last_error is not None:
                document.warnings.append(
                    ExtractionWarning(
                        code=(
                            "PDF_NATIVE_TABLE_"
                            "EXTRACTION_FAILED"
                        ),
                        message=(
                            f"Page {page_idx}: "
                            f"{last_error}"
                        ),
                        locator=SourceLocator(
                            asset_id=asset_id,
                            page=page_idx,
                        ),
                    )
                )

            return []

        result: list[
            ExtractedTable
        ] = []

        for table_idx, table in enumerate(
            getattr(
                table_finder,
                "tables",
                [],
            ),
            start=1,
        ):
            try:
                extracted = (
                    table.extract()
                )
            except Exception as exc:
                document.warnings.append(
                    ExtractionWarning(
                        code=(
                            "PDF_TABLE_"
                            "EXTRACT_FAILED"
                        ),
                        message=(
                            f"Page {page_idx}, "
                            f"table {table_idx}: "
                            f"{exc}"
                        ),
                        locator=SourceLocator(
                            asset_id=asset_id,
                            page=page_idx,
                        ),
                    )
                )
                continue

            converted = (
                self._convert_raw_table(
                    extracted,
                    asset_id=asset_id,
                    page_number=page_idx,
                    table_index=table_idx,
                    method=(
                        "pymupdf_layout"
                        if LAYOUT_AVAILABLE
                        else "pymupdf"
                    ),
                )
            )

            if converted is not None:
                result.append(
                    converted
                )

        return result

    def _pdfplumber_fallback(
        self,
        *,
        path: Path,
        page_index: int,
        page_number: int,
        asset_id: str,
        document: ExtractedDocument,
    ) -> list[ExtractedTable]:
        """
        Secondary table reconstruction.

        First try vector lines, then text alignment. We keep only plausible
        tables so ordinary paragraphs are not turned into fake tables.
        """
        try:
            import pdfplumber
        except Exception:
            return []

        settings_candidates = [
            {
                "vertical_strategy": "lines",
                "horizontal_strategy": "lines",
                "snap_tolerance": 4,
                "join_tolerance": 4,
                "intersection_tolerance": 6,
            },
            {
                "vertical_strategy": "text",
                "horizontal_strategy": "text",
                "snap_tolerance": 4,
                "join_tolerance": 4,
                "intersection_tolerance": 6,
                "min_words_vertical": 2,
                "min_words_horizontal": 1,
            },
        ]

        best: list[
            ExtractedTable
        ] = []

        try:
            with pdfplumber.open(
                str(path)
            ) as plumber_pdf:
                plumber_page = (
                    plumber_pdf.pages[
                        page_index
                    ]
                )

                for settings_index, settings in enumerate(
                    settings_candidates,
                    start=1,
                ):
                    raw_tables = (
                        plumber_page
                        .extract_tables(
                            table_settings=settings
                        )
                    )

                    current: list[
                        ExtractedTable
                    ] = []

                    for table_index, raw in enumerate(
                        raw_tables,
                        start=1,
                    ):
                        converted = (
                            self._convert_raw_table(
                                raw,
                                asset_id=asset_id,
                                page_number=page_number,
                                table_index=table_index,
                                method=(
                                    "pdfplumber_"
                                    f"{settings_index}"
                                ),
                            )
                        )

                        if (
                            converted is not None
                            and self._plausible_table(
                                converted
                            )
                        ):
                            current.append(
                                converted
                            )

                    if self._table_score(
                        current
                    ) > self._table_score(
                        best
                    ):
                        best = current

        except Exception as exc:
            document.warnings.append(
                ExtractionWarning(
                    code=(
                        "PDFPLUMBER_"
                        "FALLBACK_FAILED"
                    ),
                    message=(
                        f"Page {page_number}: "
                        f"{exc}"
                    ),
                    locator=SourceLocator(
                        asset_id=asset_id,
                        page=page_number,
                    ),
                )
            )

        return best

    def _convert_raw_table(
        self,
        raw: list | None,
        *,
        asset_id: str,
        page_number: int,
        table_index: int,
        method: str,
    ) -> ExtractedTable | None:
        if not raw:
            return None

        normalized_rows = []

        max_columns = max(
            (
                len(row)
                for row in raw
                if row
            ),
            default=0,
        )

        if max_columns < 2:
            return None

        for raw_row in raw:
            row = list(
                raw_row
                or []
            )

            while (
                len(row)
                < max_columns
            ):
                row.append(None)

            normalized_rows.append(
                [
                    _clean_cell(value)
                    for value in row
                ]
            )

        # Drop completely empty rows.
        normalized_rows = [
            row
            for row
            in normalized_rows
            if any(
                value not in (
                    None,
                    "",
                )
                for value in row
            )
        ]

        if len(
            normalized_rows
        ) < 2:
            return None

        header = (
            normalized_rows[0]
        )

        columns = [
            _header_name(
                value,
                index,
            )
            for index, value
            in enumerate(header)
        ]

        table_id = (
            f"{asset_id}:"
            f"p{page_number}:"
            f"{method}:"
            f"t{table_index}"
        )

        extracted_rows = []

        for row_number, raw_row in enumerate(
            normalized_rows[1:],
            start=2,
        ):
            extracted_row = []

            for column_index, raw_value in enumerate(
                raw_row
            ):
                column = columns[
                    column_index
                ]

                extracted_row.append(
                    ExtractedValue(
                        raw_value=raw_value,
                        locator=SourceLocator(
                            asset_id=asset_id,
                            page=page_number,
                            row=row_number,
                            column=column,
                            table_id=table_id,
                        ),
                    )
                )

            extracted_rows.append(
                extracted_row
            )

        return ExtractedTable(
            table_id=table_id,
            name=(
                f"Page {page_number} "
                f"table {table_index}"
            ),
            columns=columns,
            rows=extracted_rows,
            locator=SourceLocator(
                asset_id=asset_id,
                page=page_number,
                table_id=table_id,
            ),
            metadata={
                "extraction_method":
                method,

                "raw_row_count":
                len(normalized_rows),

                "column_count":
                max_columns,
            },
        )

    def _plausible_table(
        self,
        table: ExtractedTable,
    ) -> bool:
        rows = len(
            table.rows
        )

        columns = len(
            table.columns
        )

        if (
            columns < 3
            or rows < 2
        ):
            return False

        # Kazhydromet hydrology/reservoir tables are compact but contain many
        # cells. This also filters out accidental 2xN paragraph groupings.
        populated = 0
        total = 0

        for row in table.rows:
            for value in row:
                total += 1

                if (
                    value.raw_value
                    not in (
                        None,
                        "",
                    )
                ):
                    populated += 1

        density = (
            populated / total
            if total
            else 0
        )

        return (
            density >= 0.25
        )

    @staticmethod
    def _table_score(
        tables: list[
            ExtractedTable
        ],
    ) -> int:
        return sum(
            len(table.rows)
            * len(table.columns)
            for table in tables
        )
