from src.importers.kz_hydro_registry import (
    explicit_station_name,
    parse_coordinates,
)


def test_separator_hyphen_is_not_negative_coordinate():
    result = parse_coordinates(
        "Широта -43.3882250\n"
        "Долгота -73.878060"
    )

    assert result["latitude"] == 43.388225
    assert result["longitude"] == 73.87806
    assert result["coordinate_quality"] == "source_parsed"


def test_no_fake_station_proper_name_for_company_only_row():
    name, quality = explicit_station_name(
        "ТОО «Казэлектро энергия»",
        "87015559530",
        4,
    )

    assert name == (
        "ГЭС при ТОО «Казэлектро энергия» "
        "[строка реестра 4]"
    )
    assert quality == "registry_hpp_without_explicit_name"


def test_explicit_hpp_name_is_preserved():
    name, quality = explicit_station_name(
        "ТОО «ГЭС Лепсы»",
        "87015559530",
        15,
    )

    assert name == "ГЭС Лепсы"
    assert quality == "explicit_organization_label"
