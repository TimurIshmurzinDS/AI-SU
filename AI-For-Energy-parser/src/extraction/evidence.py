from __future__ import annotations

import json
from typing import Any

from src.extraction.evidence_models import EvidenceUnit
from src.extraction.models import (
    ExtractedDocument,
    ExtractedTable,
)
from src.ingestion.models import SourceAsset


def _json_text(value: Any) -> str:
    try:
        return json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            default=str,
        )
    except Exception:
        return str(value)


def _first_row_locator(row):
    for value in row:
        if value.locator is not None:
            return value.locator

    return None


def _table_row_text(
    table: ExtractedTable,
    row,
) -> str:
    parts = []

    for index, column in enumerate(
        table.columns
    ):
        raw = (
            row[index].raw_value
            if index < len(row)
            else None
        )

        if raw is None:
            continue

        text = str(raw).strip()

        if not text:
            continue

        parts.append(
            f"{column}: {text}"
        )

    return " | ".join(parts)


class EvidenceCollector:
    """
    Build a single evidence stream from ALL extraction channels.

    A table is not privileged over a paragraph, JSON record, metadata field,
    geometry, image or link. They are all evidence units with provenance.
    """

    def collect(
        self,
        asset: SourceAsset,
        document: ExtractedDocument,
    ) -> list[EvidenceUnit]:
        units: list[EvidenceUnit] = []

        parser_name = document.parser_name
        source_format = (
            asset.detected_format.value
        )

        # 1. Metadata is evidence too: dates, region hints, URL, source, parser
        # diagnostics, document title, etc.
        metadata_content = {
            "asset_id": asset.asset_id,
            "ingestion_id": asset.ingestion_id,
            "source_origin": (
                asset.source_origin.value
            ),
            "source_name": asset.source_name,
            "source_url": asset.source_url,
            "original_filename": (
                asset.original_filename
            ),
            "publication_date": (
                asset.publication_date.isoformat()
                if asset.publication_date
                else None
            ),
            "region_hint": asset.region_hint,
            "sha256": asset.sha256,
            "size_bytes": asset.size_bytes,
            "detected_format": (
                asset.detected_format.value
            ),
            "detected_mime": (
                asset.detected_mime
            ),
            "asset_metadata": (
                asset.metadata
            ),
            "document_metadata": (
                document.metadata
            ),
        }

        units.append(
            EvidenceUnit(
                asset_id=asset.asset_id,
                kind="metadata",
                content=metadata_content,
                text=_json_text(
                    metadata_content
                ),
                parser_name=parser_name,
                source_format=source_format,
                metadata={
                    "scope":
                    "source_and_document"
                },
            )
        )

        # 2. Every text/layout block.
        for block in document.text_blocks:
            text = (
                block.text
                or ""
            ).strip()

            if not text:
                continue

            units.append(
                EvidenceUnit(
                    asset_id=asset.asset_id,
                    kind="text_block",
                    content={
                        "text": text,
                    },
                    text=text,
                    locator=block.locator,
                    parser_name=parser_name,
                    source_format=source_format,
                    extraction_confidence=(
                        block
                        .extraction_confidence
                    ),
                    metadata={
                        "block_id":
                        block.block_id,
                        **block.metadata,
                    },
                )
            )

        # 3. Every table row.
        #
        # Cell-level provenance already lives in Extraction IR. Evidence uses
        # row-level units so large Excel sheets do not explode into millions
        # of tiny evidence objects.
        for table in document.tables:
            for row_index, row in enumerate(
                table.rows,
                start=1,
            ):
                values = {}

                for column_index, column in enumerate(
                    table.columns
                ):
                    raw = (
                        row[column_index]
                        .raw_value
                        if column_index
                        < len(row)
                        else None
                    )

                    values[column] = raw

                units.append(
                    EvidenceUnit(
                        asset_id=asset.asset_id,
                        kind="table_row",
                        content={
                            "table_id":
                            table.table_id,
                            "table_name":
                            table.name,
                            "columns":
                            table.columns,
                            "values":
                            values,
                        },
                        text=_table_row_text(
                            table,
                            row,
                        ),
                        locator=(
                            _first_row_locator(
                                row
                            )
                            or table.locator
                        ),
                        parser_name=parser_name,
                        source_format=source_format,
                        metadata={
                            "table_id":
                            table.table_id,
                            "table_name":
                            table.name,
                            "row_index":
                            row_index,
                            **table.metadata,
                        },
                    )
                )

        # 4. Hierarchical JSON/XML records.
        for group in document.record_groups:
            for record_index, record in enumerate(
                group.records,
                start=1,
            ):
                raw_record = {
                    key:
                    value.raw_value
                    for key, value
                    in record.items()
                }

                raw_parent_context = getattr(
                    group,
                    "parent_context",
                    {},
                ) or {}

                parent_context = {}

                for key, value in raw_parent_context.items():
                    parent_context[key] = (
                        value.raw_value
                        if hasattr(value, "raw_value")
                        else value
                    )

                locator = (
                    group.locator
                )

                for value in record.values():
                    if (
                        value.locator
                        is not None
                    ):
                        locator = (
                            value.locator
                        )
                        break

                content = {
                    "group_id":
                    group.group_id,
                    "group_name":
                    group.name,
                    "record":
                    raw_record,
                    "parent_context":
                    parent_context,
                }

                units.append(
                    EvidenceUnit(
                        asset_id=asset.asset_id,
                        kind="record",
                        content=content,
                        text=_json_text(
                            content
                        ),
                        locator=locator,
                        parser_name=parser_name,
                        source_format=source_format,
                        metadata={
                            "group_id":
                            group.group_id,
                            "group_name":
                            group.name,
                            "record_index":
                            record_index,
                        },
                    )
                )

        # 5. Spatial features.
        for feature in (
            document.spatial_features
        ):
            properties = {
                key:
                value.raw_value
                for key, value
                in feature
                .properties
                .items()
            }

            content = {
                "geometry":
                feature.geometry,
                "properties":
                properties,
                "original_crs":
                feature.original_crs,
            }

            units.append(
                EvidenceUnit(
                    asset_id=asset.asset_id,
                    kind="spatial_feature",
                    content=content,
                    text=_json_text(
                        content
                    ),
                    locator=feature.locator,
                    parser_name=parser_name,
                    source_format=source_format,
                    metadata={
                        "feature_id":
                        feature.feature_id
                    },
                )
            )

        # 6. Downloadable / discovered linked resources.
        for linked in (
            document.linked_assets
        ):
            content = {
                "url":
                linked.url,
                "label":
                linked.label,
                "suspected_format":
                linked.suspected_format,
            }

            units.append(
                EvidenceUnit(
                    asset_id=asset.asset_id,
                    kind="linked_asset",
                    content=content,
                    text=" | ".join(
                        str(value)
                        for value
                        in [
                            linked.label,
                            linked.url,
                            linked.suspected_format,
                        ]
                        if value
                    ),
                    locator=linked.locator,
                    parser_name=parser_name,
                    source_format=source_format,
                )
            )

        # 7. Images / figures.
        #
        # At this stage this unit describes the image and its location. A later
        # OCR/vision extractor can attach derived text/facts while preserving
        # this exact source image evidence.
        for image in document.images:
            content = {
                "image_id":
                image.image_id,
                "stored_path":
                image.stored_path,
                "width":
                image.width,
                "height":
                image.height,
                "metadata":
                image.metadata,
            }

            units.append(
                EvidenceUnit(
                    asset_id=asset.asset_id,
                    kind="image",
                    content=content,
                    text=_json_text(
                        content
                    ),
                    locator=image.locator,
                    parser_name=parser_name,
                    source_format=source_format,
                    metadata={
                        "requires_vision":
                        True
                    },
                )
            )

        return units
