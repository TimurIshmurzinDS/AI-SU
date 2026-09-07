from datetime import date

from src.core.enums import (
    AssetFormat,
    SourceOrigin,
)
from src.extraction.evidence_models import (
    EvidenceUnit,
)
from src.extraction.models import (
    SourceLocator,
)
from src.facts.kazhydromet_table_extractor import (
    KazhydrometTableFactExtractor,
)
from src.ingestion.models import (
    SourceAsset,
)


def table_row(
    values,
    *,
    table_id,
    columns,
    row,
    page=2,
):
    locator = SourceLocator(
        asset_id="asset_test",
        page=page,
        row=row,
        table_id=table_id,
    )

    return EvidenceUnit(
        asset_id="asset_test",
        kind="table_row",
        content={
            "table_id":
            table_id,

            "table_name":
            table_id,

            "columns":
            columns,

            "values":
            dict(
                zip(
                    columns,
                    values,
                )
            ),
        },
        locator=locator,
        metadata={
            "table_id":
            table_id,

            "row_index":
            row,
        },
    )


def test_kazhydromet_table_evidence_produces_facts():
    asset = SourceAsset(
        asset_id="asset_test",
        ingestion_id="ing_test",
        source_origin=(
            SourceOrigin
            .AUTO_DOWNLOAD
        ),
        original_filename="bulletin.pdf",
        source_name="kazhydromet",
        publication_date=date(
            2026,
            8,
            21,
        ),
        region_hint="Zhambyl",
        detected_format=(
            AssetFormat.PDF
        ),
    )

    hydro_columns = [
        "Название гидрологического поста",
        "Критический уровень воды, см",
        "Уровень воды, см",
        "Изменение уровня воды за сутки, ±см",
        "Расход воды, м3/сек",
        "Состояние водного объекта",
    ]

    reservoir_columns = [
        "Название",
        "Нормальный подпорный уровень. Уровень воды, м БС",
        "Нормальный подпорный уровень. Объем, млн. м3",
        "Фактические данные. Уровень воды, м БС",
        "Фактические данные. Объем, млн. м3",
        "Приток, м3/с",
        "Сброс, м3/с",
    ]

    evidence = [
        table_row(
            [
                "р.Шу-с.Белбасар",
                546,
                204,
                0,
                17.7,
                "-",
            ],
            table_id="hydro",
            columns=hydro_columns,
            row=2,
        ),
        table_row(
            [
                "р.Талас-с.Жасоркен",
                345,
                117,
                0,
                22.5,
                "-",
            ],
            table_id="hydro",
            columns=hydro_columns,
            row=3,
        ),
        table_row(
            [
                "Тасоткел",
                519.0,
                620.0,
                512.56,
                247.9,
                9.4,
                28.0,
            ],
            table_id="reservoir",
            columns=reservoir_columns,
            row=2,
        ),
    ]

    facts = (
        KazhydrometTableFactExtractor()
        .extract(
            asset,
            evidence,
        )
    )

    assert any(
        fact.parameter
        == "water_level"
        and fact.value
        == 204
        for fact
        in facts
    )

    assert any(
        fact.parameter
        == "discharge"
        and fact.value
        == 17.7
        for fact
        in facts
    )

    assert any(
        fact.domain
        == "reservoir"
        and fact.parameter
        == "actual_volume"
        and fact.value
        == 247.9
        for fact
        in facts
    )

    assert all(
        fact.evidence
        for fact
        in facts
    )
