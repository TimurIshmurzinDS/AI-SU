from datetime import date

from src.core.enums import (
    AssetFormat,
    SourceOrigin,
)
from src.domain.kazhydromet.extractor import (
    KazhydrometHydrologyExtractor,
)
from src.extraction.models import (
    ExtractedDocument,
    ExtractedTable,
    ExtractedValue,
    SourceLocator,
)
from src.ingestion.models import (
    SourceAsset,
)


def value(
    raw,
    *,
    asset_id="asset_test",
    page=2,
    table_id="hydro",
    row=2,
):
    return ExtractedValue(
        raw_value=raw,
        locator=SourceLocator(
            asset_id=asset_id,
            page=page,
            table_id=table_id,
            row=row,
        ),
    )


def test_russian_hydrology_and_reservoir_tables():
    asset = SourceAsset(
        asset_id="asset_test",
        ingestion_id="ing_test",
        source_origin=(
            SourceOrigin
            .AUTO_DOWNLOAD
        ),
        original_filename="bulletin.pdf",
        source_name="kazhydromet",
        source_url="https://example.org/a.pdf",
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

    hydrology = ExtractedTable(
        table_id="hydro",
        columns=[
            "Название гидрологического поста",
            "Критический уровень воды, см",
            "Уровень воды, см",
            "Изменение уровня воды за сутки, ±см",
            "Расход воды, м³/сек",
            "Состояние водного объекта, толщина льда, см",
        ],
        rows=[
            [
                value(
                    "р.Шу-с.Белбасар"
                ),
                value(546),
                value(206),
                value("+1"),
                value(20.2),
                value("-"),
            ],
            [
                value(
                    "оз.Балкаш–с.Мынарал **",
                    row=3,
                ),
                value(
                    404,
                    row=3,
                ),
                value(
                    133,
                    row=3,
                ),
                value(
                    -9,
                    row=3,
                ),
                value(
                    "-",
                    row=3,
                ),
                value(
                    "-",
                    row=3,
                ),
            ],
        ],
    )

    reservoirs = ExtractedTable(
        table_id="reservoir",
        columns=[
            "Название",
            "Нормальный подпорный уровень. Уровень воды, м БС",
            "Нормальный подпорный уровень. Объем, млн. м3",
            "Фактические данные. Уровень воды, м БС",
            "Фактические данные. Объем, млн. м3",
            "Приток, м3/с",
            "Сброс, м3/с",
        ],
        rows=[
            [
                value(
                    "Тасоткел",
                    table_id="reservoir",
                ),
                value(
                    519.00,
                    table_id="reservoir",
                ),
                value(
                    620.000,
                    table_id="reservoir",
                ),
                value(
                    514.13,
                    table_id="reservoir",
                ),
                value(
                    313.5,
                    table_id="reservoir",
                ),
                value(
                    3.9,
                    table_id="reservoir",
                ),
                value(
                    34.0,
                    table_id="reservoir",
                ),
            ]
        ],
    )

    document = (
        ExtractedDocument(
            asset_id="asset_test",
            parser_name="pdf",
            tables=[
                hydrology,
                reservoirs,
            ],
        )
    )

    result = (
        KazhydrometHydrologyExtractor()
        .extract(
            asset,
            document,
        )
    )

    assert len(
        result.hydrology
    ) == 2

    assert (
        result.hydrology[0]
        .water_level_cm
        == 206
    )

    assert (
        result.hydrology[0]
        .discharge_m3_s
        == 20.2
    )

    assert (
        result.hydrology[1]
        .level_only_post
        is True
    )

    assert len(
        result.reservoirs
    ) == 1

    assert (
        result.reservoirs[0]
        .actual_volume_mln_m3
        == 313.5
    )

    assert (
        result.reservoirs[0]
        .release_m3_s
        == 34.0
    )


def test_prefers_russian_over_kazakh_duplicate():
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
    )

    kk = ExtractedTable(
        table_id="kk",
        columns=[
            "Гидрологиялық бекеттердің атауы",
            "Судың шектік деңгейі, см",
            "Су деңгейі, см",
            "Су деңгейінің тәулік ішінде өзгеруі, ± см",
            "Су өтімі, м³/сек",
            "Судың жағдайы, мұздың қалыңдығы, см",
        ],
        rows=[
            [
                value(
                    "Шу өз.-Белбасар а.",
                    table_id="kk",
                    page=1,
                ),
                value(
                    546,
                    table_id="kk",
                    page=1,
                ),
                value(
                    206,
                    table_id="kk",
                    page=1,
                ),
                value(
                    1,
                    table_id="kk",
                    page=1,
                ),
                value(
                    20.2,
                    table_id="kk",
                    page=1,
                ),
                value(
                    "-",
                    table_id="kk",
                    page=1,
                ),
            ]
        ],
    )

    ru = ExtractedTable(
        table_id="ru",
        columns=[
            "Название гидрологического поста",
            "Критический уровень воды, см",
            "Уровень воды, см",
            "Изменение уровня воды за сутки, ±см",
            "Расход воды, м³/сек",
            "Состояние водного объекта, толщина льда, см",
        ],
        rows=[
            [
                value(
                    "р.Шу-с.Белбасар",
                    table_id="ru",
                    page=2,
                ),
                value(
                    546,
                    table_id="ru",
                    page=2,
                ),
                value(
                    206,
                    table_id="ru",
                    page=2,
                ),
                value(
                    1,
                    table_id="ru",
                    page=2,
                ),
                value(
                    20.2,
                    table_id="ru",
                    page=2,
                ),
                value(
                    "-",
                    table_id="ru",
                    page=2,
                ),
            ]
        ],
    )

    document = (
        ExtractedDocument(
            asset_id="asset_test",
            tables=[kk, ru],
        )
    )

    result = (
        KazhydrometHydrologyExtractor()
        .extract(
            asset,
            document,
        )
    )

    assert len(
        result.hydrology
    ) == 1

    assert (
        result.hydrology[0]
        .source_language
        == "ru"
    )
