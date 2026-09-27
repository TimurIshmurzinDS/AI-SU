from datetime import date

from src.core.enums import SourceOrigin
from src.domain.kazhydromet.extractor import (
    KazhydrometHydrologyExtractor,
    is_hydrology_table,
    is_reservoir_table,
)
from src.extraction.models import ExtractedDocument, ExtractedTable, ExtractedValue
from src.ingestion.models import SourceAsset


def _row(*values):
    return [ExtractedValue(raw_value=value) for value in values]


def test_year_comparison_storage_table_maps_to_reservoir_volume():
    table = ExtractedTable(
        table_id="storage",
        columns=[
            "СОСТОЯНИЕ НАПОЛНЕНИЯ ВОДОХРАНИЛИЩ",
            "column_2",
            "column_3",
            "column_4",
            "column_5",
        ],
        rows=[
            _row("", "Полный объем, млн. м3", "Объем, млн. м3", "", ""),
            _row("", "", "Дата", "2026 г.", "2025 г."),
            _row("Капшагайское (Алматин. обл.)", "28100", "30.04", "18420", "17110"),
        ],
    )
    asset = SourceAsset(
        asset_id="asset_storage",
        ingestion_id="ing_storage",
        source_origin=SourceOrigin.AUTO_DOWNLOAD,
        original_filename="bulletin.docx",
        source_name="kazhydromet",
        publication_date=date(2026, 4, 30),
    )

    result = KazhydrometHydrologyExtractor().extract(
        asset,
        ExtractedDocument(asset_id=asset.asset_id, parser_name="docx", tables=[table]),
    )

    assert is_hydrology_table(table) is False
    assert is_reservoir_table(table) is True
    assert result.hydrology == []
    assert len(result.reservoirs) == 1
    assert result.reservoirs[0].normal_volume_mln_m3 == 28100
    assert result.reservoirs[0].actual_volume_mln_m3 == 18420


def test_storage_row_date_must_match_publication_date():
    table = ExtractedTable(
        columns=["ВОДОХРАНИЛИЩ", "column_2", "column_3", "column_4", "column_5"],
        rows=[
            _row("", "Полный объем", "Объем", "", ""),
            _row("", "", "Дата", "2026 г.", "2025 г."),
            _row("Капшагайское", "28100", "29.04", "18420", "17110"),
            _row("Бартогайское", "320", "29.04", "250", "240"),
        ],
    )
    asset = SourceAsset(
        source_origin=SourceOrigin.AUTO_DOWNLOAD,
        original_filename="bulletin.docx",
        publication_date=date(2026, 4, 30),
    )

    result = KazhydrometHydrologyExtractor().extract(
        asset,
        ExtractedDocument(asset_id=asset.asset_id, parser_name="docx", tables=[table]),
    )

    assert result.reservoirs == []
