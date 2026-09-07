from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from src.core.enums import AssetFormat
from src.extraction.models import (
    ExtractedDocument,
    ExtractedTable,
    ExtractedValue,
    LinkedAsset,
    RecordGroup,
    SourceLocator,
    TextBlock,
)
from src.ingestion.models import SourceAsset
from src.parsers.base import BaseParser, ParserInspection


DOWNLOAD_EXTENSIONS = {
    ".pdf",
    ".xlsx",
    ".xls",
    ".csv",
    ".tsv",
    ".json",
    ".jsonl",
    ".xml",
    ".zip",
    ".geojson",
    ".txt",
    ".doc",
    ".docx",
    ".ppt",
    ".pptx",
    ".parquet",
}


def _linked_asset(
    *,
    asset: SourceAsset,
    url: str,
    suspected_format: str | None,
    label: str | None,
    kind: str,
    tag: str,
) -> LinkedAsset:
    absolute = (
        urljoin(
            asset.source_url,
            url,
        )
        if asset.source_url
        else url
    )

    return LinkedAsset(
        url=absolute,
        suspected_format=(
            suspected_format
        ),
        label=label,
        metadata={
            "kind":
            kind,

            "html_tag":
            tag,
        },
    )


class HTMLParser(BaseParser):
    name = "html"

    def supports(
        self,
        asset: SourceAsset,
    ) -> bool:
        return (
            asset.detected_format
            == AssetFormat.HTML
        )

    def inspect(
        self,
        asset: SourceAsset,
    ) -> ParserInspection:
        path = Path(
            asset.stored_path
            or asset.input_path
            or ""
        )

        soup = BeautifulSoup(
            path.read_text(
                encoding="utf-8",
                errors="replace",
            ),
            "lxml",
        )

        return ParserInspection(
            parser_name=self.name,
            metadata={
                "title":
                (
                    soup.title.get_text(
                        " ",
                        strip=True,
                    )
                    if soup.title
                    else None
                ),

                "table_count":
                len(
                    soup.find_all(
                        "table"
                    )
                ),

                "link_count":
                len(
                    soup.find_all(
                        "a"
                    )
                ),

                "image_count":
                len(
                    soup.find_all(
                        "img"
                    )
                ),

                "embed_count":
                len(
                    soup.find_all(
                        [
                            "iframe",
                            "embed",
                        ]
                    )
                ),

                "json_ld_count":
                len(
                    soup.find_all(
                        "script",
                        attrs={
                            "type":
                            "application/ld+json"
                        },
                    )
                ),
            },
        )

    def extract(
        self,
        asset: SourceAsset,
        config: dict | None = None,
    ) -> ExtractedDocument:
        path = Path(
            asset.stored_path
            or asset.input_path
            or ""
        )

        soup = BeautifulSoup(
            path.read_text(
                encoding="utf-8",
                errors="replace",
            ),
            "lxml",
        )

        doc = ExtractedDocument(
            asset_id=asset.asset_id,
            parser_name=self.name,
        )

        max_rows = (
            config
            or {}
        ).get(
            "max_rows"
        )

        if soup.title:
            doc.metadata[
                "title"
            ] = (
                soup.title.get_text(
                    " ",
                    strip=True,
                )
            )

        metadata = {}

        for meta in soup.find_all(
            "meta"
        ):
            key = (
                meta.get(
                    "name"
                )
                or meta.get(
                    "property"
                )
                or meta.get(
                    "http-equiv"
                )
            )

            value = meta.get(
                "content"
            )

            if key and value:
                metadata[
                    str(
                        key
                    )
                ] = str(
                    value
                )

        if metadata:
            doc.metadata[
                "html_meta"
            ] = metadata

        canonical = soup.find(
            "link",
            rel=lambda value: (
                value
                and "canonical"
                in (
                    value
                    if isinstance(
                        value,
                        list,
                    )
                    else [
                        value
                    ]
                )
            ),
        )

        if (
            canonical
            and canonical.get(
                "href"
            )
        ):
            doc.metadata[
                "canonical_url"
            ] = urljoin(
                asset.source_url
                or "",
                canonical[
                    "href"
                ],
            )

        for idx, node in enumerate(
            soup.find_all(
                [
                    "h1",
                    "h2",
                    "h3",
                    "h4",
                    "p",
                    "li",
                    "blockquote",
                    "figcaption",
                ]
            ),
            start=1,
        ):
            text = node.get_text(
                " ",
                strip=True,
            )

            if text:
                doc.text_blocks.append(
                    TextBlock(
                        text=text,
                        locator=(
                            SourceLocator(
                                asset_id=(
                                    asset.asset_id
                                )
                            )
                        ),
                        metadata={
                            "tag":
                            node.name,

                            "index":
                            idx,
                        },
                    )
                )

        for table_idx, html_table in enumerate(
            soup.find_all(
                "table"
            ),
            start=1,
        ):
            raw_rows = (
                html_table.find_all(
                    "tr"
                )
            )

            if not raw_rows:
                continue

            headers = (
                raw_rows[
                    0
                ].find_all(
                    [
                        "th",
                        "td",
                    ]
                )
            )

            columns = [
                (
                    cell.get_text(
                        " ",
                        strip=True,
                    )
                    or f"column_{i + 1}"
                )
                for i, cell
                in enumerate(
                    headers
                )
            ]

            table_id = (
                f"{asset.asset_id}:"
                f"html:{table_idx}"
            )

            table = ExtractedTable(
                table_id=table_id,
                name=(
                    f"HTML table "
                    f"{table_idx}"
                ),
                columns=columns,
                locator=(
                    SourceLocator(
                        asset_id=(
                            asset.asset_id
                        ),
                        table_id=(
                            table_id
                        ),
                    )
                ),
            )

            for row_idx, tr in enumerate(
                raw_rows[
                    1:
                ],
                start=2,
            ):
                if (
                    max_rows
                    is not None
                    and len(
                        table.rows
                    )
                    >= int(
                        max_rows
                    )
                ):
                    break

                row = []

                for col_idx, cell in enumerate(
                    tr.find_all(
                        [
                            "td",
                            "th",
                        ]
                    )
                ):
                    column = (
                        columns[
                            col_idx
                        ]
                        if col_idx
                        < len(
                            columns
                        )
                        else (
                            f"column_"
                            f"{col_idx + 1}"
                        )
                    )

                    row.append(
                        ExtractedValue(
                            raw_value=(
                                cell.get_text(
                                    " ",
                                    strip=True,
                                )
                            ),
                            locator=(
                                SourceLocator(
                                    asset_id=(
                                        asset.asset_id
                                    ),
                                    row=(
                                        row_idx
                                    ),
                                    column=(
                                        column
                                    ),
                                    table_id=(
                                        table_id
                                    ),
                                )
                            ),
                        )
                    )

                table.rows.append(
                    row
                )

            doc.tables.append(
                table
            )

        for script_idx, script in enumerate(
            soup.find_all(
                "script"
            ),
            start=1,
        ):
            script_type = (
                str(
                    script.get(
                        "type"
                    )
                    or ""
                )
                .strip()
                .casefold()
            )

            if script_type not in {
                "application/ld+json",
                "application/json",
            }:
                continue

            raw = (
                script.string
                or script.get_text(
                    "\n",
                    strip=True,
                )
                or ""
            ).strip()

            if not raw:
                continue

            try:
                payload = json.loads(
                    raw
                )
            except (
                json.JSONDecodeError,
                TypeError,
            ):
                continue

            group = RecordGroup(
                name=(
                    f"HTML embedded JSON "
                    f"{script_idx}"
                ),
                records=[
                    {
                        "payload":
                        ExtractedValue(
                            raw_value=(
                                payload
                            ),
                            locator=(
                                SourceLocator(
                                    asset_id=(
                                        asset.asset_id
                                    )
                                )
                            ),
                        )
                    }
                ],
                locator=(
                    SourceLocator(
                        asset_id=(
                            asset.asset_id
                        )
                    )
                ),
            )

            doc.record_groups.append(
                group
            )

        seen_linked = set()

        def add_linked(
            linked: LinkedAsset,
        ):
            key = (
                linked.url,
                linked.metadata
                .get(
                    "kind"
                ),
            )

            if key in seen_linked:
                return

            seen_linked.add(
                key
            )

            doc.linked_assets.append(
                linked
            )

        for link in soup.find_all(
            "a",
            href=True,
        ):
            href = str(
                link[
                    "href"
                ]
            ).strip()

            clean = (
                href.casefold()
                .split(
                    "?",
                    1,
                )[
                    0
                ]
            )

            if any(
                clean.endswith(
                    ext
                )
                for ext
                in DOWNLOAD_EXTENSIONS
            ):
                suffix = Path(
                    clean
                ).suffix.lstrip(
                    "."
                )

                add_linked(
                    _linked_asset(
                        asset=asset,
                        url=href,
                        suspected_format=(
                            suffix
                            or None
                        ),
                        label=(
                            link.get_text(
                                " ",
                                strip=True,
                            )
                            or None
                        ),
                        kind="download",
                        tag="a",
                    )
                )

        for image in soup.find_all(
            "img",
            src=True,
        ):
            src = str(
                image[
                    "src"
                ]
            ).strip()

            if not src:
                continue

            suffix = (
                Path(
                    src.split(
                        "?",
                        1,
                    )[
                        0
                    ]
                )
                .suffix
                .lstrip(
                    "."
                )
                or None
            )

            add_linked(
                _linked_asset(
                    asset=asset,
                    url=src,
                    suspected_format=(
                        suffix
                    ),
                    label=(
                        image.get(
                            "alt"
                        )
                        or None
                    ),
                    kind="image",
                    tag="img",
                )
            )

        for frame in soup.find_all(
            [
                "iframe",
                "embed",
            ]
        ):
            src = str(
                frame.get(
                    "src"
                )
                or ""
            ).strip()

            if not src:
                continue

            add_linked(
                _linked_asset(
                    asset=asset,
                    url=src,
                    suspected_format=(
                        "html"
                    ),
                    label=(
                        frame.get(
                            "title"
                        )
                        or None
                    ),
                    kind="embed",
                    tag=(
                        frame.name
                    ),
                )
            )

        return doc
