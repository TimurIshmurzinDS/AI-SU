from src.importers.kz_hydro_registry import (
    explicit_station_name,
)


def test_ges_lepsy_is_not_truncated():
    name, quality = explicit_station_name(
        "ТОО «ГЭС Лепсы»",
        "",
        15,
    )

    assert name == "ГЭС Лепсы"
    assert "ТОО" not in name
    assert quality.startswith(
        "explicit_organization_label"
    )


def test_ges_lepsy_with_contact_number_is_not_truncated():
    name, _ = explicit_station_name(
        "ТОО «ГЭС Лепсы»",
        "87015559530",
        15,
    )

    assert name == "ГЭС Лепсы"


def test_multi_hpp_quality_keeps_backward_compatible_value():
    org = (
        "ТОО «Sun Volt» "
        "(Койлыкская ГЭС-3, "
        "Бибаканская ГЭС-4)"
    )

    name, quality = explicit_station_name(
        org,
        "",
        10,
    )

    assert name == (
        "ГЭС при ТОО «Sun Volt» [строка реестра 10]"
    )
    assert (
        quality
        == "multi_hpp_organization_needs_disambiguation"
    )
