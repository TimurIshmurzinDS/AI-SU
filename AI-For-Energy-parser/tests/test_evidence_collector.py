from src.core.enums import (
    AssetFormat,
    SourceOrigin,
)
from src.extraction.evidence import (
    EvidenceCollector,
)
from src.extraction.models import (
    ExtractedDocument,
    ExtractedImage,
    ExtractedTable,
    ExtractedValue,
    LinkedAsset,
    RecordGroup,
    SourceLocator,
    SpatialFeature,
    TextBlock,
)
from src.ingestion.models import (
    SourceAsset,
)


def test_collects_all_evidence_kinds():
    asset = SourceAsset(
        asset_id="asset_test",
        ingestion_id="ing_test",
        source_origin=(
            SourceOrigin.MANUAL
        ),
        original_filename="sample.pdf",
        detected_format=(
            AssetFormat.PDF
        ),
    )

    locator = SourceLocator(
        asset_id="asset_test",
        page=1,
    )

    document = ExtractedDocument(
        asset_id="asset_test",
        parser_name="pdf",
        text_blocks=[
            TextBlock(
                text="Useful paragraph",
                locator=locator,
            )
        ],
        tables=[
            ExtractedTable(
                table_id="t1",
                columns=[
                    "river",
                    "level",
                ],
                rows=[
                    [
                        ExtractedValue(
                            raw_value="Shu",
                            locator=locator,
                        ),
                        ExtractedValue(
                            raw_value=204,
                            locator=locator,
                        ),
                    ]
                ],
                locator=locator,
            )
        ],
        record_groups=[
            RecordGroup(
                name="api",
                records=[
                    {
                        "x":
                        ExtractedValue(
                            raw_value=1,
                            locator=locator,
                        )
                    }
                ],
                locator=locator,
            )
        ],
        spatial_features=[
            SpatialFeature(
                geometry={
                    "type": "Point",
                    "coordinates": [
                        75.0,
                        43.0,
                    ],
                },
                properties={},
                locator=locator,
            )
        ],
        linked_assets=[
            LinkedAsset(
                url=(
                    "https://example.org/a.pdf"
                ),
                label="Bulletin",
                locator=locator,
            )
        ],
        images=[
            ExtractedImage(
                locator=locator,
                width=100,
                height=50,
            )
        ],
    )

    units = (
        EvidenceCollector()
        .collect(
            asset,
            document,
        )
    )

    kinds = {
        unit.kind
        for unit in units
    }

    assert kinds == {
        "metadata",
        "text_block",
        "table_row",
        "record",
        "spatial_feature",
        "linked_asset",
        "image",
    }
