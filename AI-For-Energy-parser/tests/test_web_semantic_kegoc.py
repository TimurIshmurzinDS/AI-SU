from src.web_semantics.adapters.kegoc import (
    KEGOCSemanticAdapter,
)


def test_kegoc_semantic_adapter_extracts_system_metrics():
    text = """
    Производство электрической энергии в Казахстане осуществляют
    248 электрических станций различной формы собственности.
    По состоянию на 01.01.2026 г. общая установленная мощность
    электростанций Казахстана составляет 26807,0 МВт,
    располагаемая мощность — 22844,2 МВт.

    Бухтарминский ГЭК ТОО «Казцинк».
    ТОО «AЭС Усть-Каменогорская ГЭС».
    ТОО «AЭС Шульбинская ГЭС».
    """

    result = (
        KEGOCSemanticAdapter()
        .extract(
            source_name="kegoc",
            url="https://www.kegoc.kz/test",
            title="KEGOC",
            text=text,
        )
    )

    facts = {
        item.parameter:
        item
        for item
        in result.facts
    }

    assert (
        facts[
            "power_station_count"
        ].value
        == 248
    )

    assert (
        facts[
            "installed_generation_capacity"
        ].value
        == 26807.0
    )

    assert (
        facts[
            "available_generation_capacity"
        ].value
        == 22844.2
    )

    assert {
        item.canonical_name
        for item
        in result.entities
    } >= {
        "Бухтарминский ГЭК",
        "Усть-Каменогорская ГЭС",
        "Шульбинская ГЭС",
    }
