from datetime import date

from src.core.enums import SourceOrigin
from src.extraction.evidence_models import EvidenceUnit
from src.extraction.models import SourceLocator
from src.facts.kazhydromet_water_quality_extractor import (
    KazhydrometWaterQualityExtractor,
)
from src.ingestion.models import SourceAsset


def _row(index: int, values: dict) -> EvidenceUnit:
    return EvidenceUnit(
        asset_id="asset_water_quality",
        kind="table_row",
        content={
            "table_id": "quality-table",
            "columns": list(values),
            "values": values,
        },
        locator=SourceLocator(
            asset_id="asset_water_quality",
            table_id="quality-table",
            row=index,
        ),
    )


def test_extracts_current_class_concentration_and_continuation_row():
    columns = {
        "Наименование водного объекта": None,
        "Класс качества воды": None,
        "column_3": None,
        "Параметры": None,
        "ед. изм.": None,
        "концентрация": None,
    }
    rows = [
        _row(1, {**columns, "Класс качества воды": "май 2023", "column_3": "май 2024"}),
        _row(2, {
            **columns,
            "Наименование водного объекта": "река Иле",
            "Класс качества воды": "2 класс",
            "column_3": "3 класс",
            "Параметры": "Аммоний ион",
            "ед. изм.": "мг/дм3",
            "концентрация": "0,543",
        }),
        _row(3, {
            **columns,
            "Параметры": "Магний",
            "ед. изм.": "мг/дм3",
            "концентрация": "24,2",
        }),
    ]
    asset = SourceAsset(
        asset_id="asset_water_quality",
        source_origin=SourceOrigin.AUTO_DOWNLOAD,
        source_name="kazhydromet",
        original_filename="bulletin.pdf",
        publication_date=date(2024, 5, 31),
        region_hint="Almaty / Almaty Region / Jetisu",
    )

    facts = KazhydrometWaterQualityExtractor().extract(asset, rows)

    assert [(fact.parameter, fact.value) for fact in facts] == [
        ("water_quality_class", 3),
        ("ammonium", 0.543),
        ("magnesium", 24.2),
    ]
    assert all(fact.entity_raw == "река Иле" for fact in facts)
    assert all(fact.observation_date == date(2024, 5, 31) for fact in facts)
    assert all(fact.evidence for fact in facts)
