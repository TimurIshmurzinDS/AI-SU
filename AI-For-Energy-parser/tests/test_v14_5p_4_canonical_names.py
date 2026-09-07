from src.importers.kz_hydro_registry import (
    explicit_station_name,
    normalize_organization_name,
)


def test_organization_title_drops_capacity_list():
    name, notes = normalize_organization_name(
        "ТОО «Каскад КГЭС» "
        "(10,08 МВт, 4,4 МВт, 4,2 МВт, 3,1 МВт)"
    )

    assert name == "ТОО «Каскад КГЭС»"
    assert "МВт" not in name
    assert notes


def test_organization_title_drops_former_name_and_hpp_list():
    name, notes = normalize_organization_name(
        "ТОО «Sun Volt» (бвыш. ТОО «Кайнар-АКБ») - "
        "(Койлыкская ГЭС-3 (Антоновская), "
        "Бибаканская ГЭС-4 (Успеновская))"
    )

    assert name == "ТОО «Sun Volt»"
    assert "Койлыкская" not in name
    assert "Бибаканская" not in name
    assert notes


def test_broken_outer_quote_org_is_still_clean():
    name, notes = normalize_organization_name(
        "ТОО «EC Energy Qazaqstan "
        "(ранее ТОО «Завод электрокабель»)"
    )

    assert name == "ТОО «EC Energy Qazaqstan»"
    assert "ранее" not in name
    assert notes


def test_legal_hpp_org_becomes_clean_plant_title():
    station, quality = explicit_station_name(
        "ТОО «ГЭС Лепсы»",
        "",
        15,
    )

    assert station == "ГЭС Лепсы"
    assert "ТОО" not in station
    assert "МВт" not in station


def test_single_hpp_annotation_becomes_station_name():
    station, quality = explicit_station_name(
        "ТОО «Baskan Power» (Верхне-Басканская ГЭС)",
        "",
        152,
    )

    assert station == "Верхне-Басканская ГЭС"
    assert quality == "explicit_hpp_annotation"


def test_multi_hpp_company_title_stays_short():
    station, quality = explicit_station_name(
        "ТОО «Sun Volt» (бвыш. ТОО «Кайнар-АКБ») - "
        "(Койлыкская ГЭС-3 (Антоновская), "
        "Бибаканская ГЭС-4 (Успеновская))",
        "",
        10,
    )

    assert station == (
        "ГЭС при ТОО «Sun Volt» [строка реестра 10]"
    )
    assert "1.6" not in station
    assert "МВт" not in station
    assert "Койлыкская" not in station
    assert "Бибаканская" not in station
    assert (
        quality
        == "multi_hpp_organization_needs_disambiguation"
    )


def test_cascade_org_is_not_presented_as_one_hpp_name():
    station, quality = explicit_station_name(
        "ТОО «Каскад КГЭС» "
        "(10,08 МВт, 4,4 МВт, 4,2 МВт, 3,1 МВт)",
        "",
        6,
    )

    assert station == (
        "ГЭС при ТОО «Каскад КГЭС» [строка реестра 6]"
    )
    assert "МВт" not in station
