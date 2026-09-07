from src.importers.kz_hydro_registry import (
    explicit_station_name,
    extract_generation_cells,
    extract_phones,
    extract_phones_with_warnings,
    normalize_display_quotes,
)


def test_phone_parser_does_not_emit_giant_concatenated_number():
    raw = (
        "8 727 291 29 65; "
        "87015559530; "
        "87074870274872832287382942509025"
    )

    phones, warnings = (
        extract_phones_with_warnings(
            raw
        )
    )

    assert "+77272912965" in phones
    assert "+77015559530" in phones

    assert not any(
        len(phone.replace("+", ""))
        > 11
        for phone in phones
    )

    assert warnings


def test_multi_hpp_organization_is_not_collapsed():
    org = (
        'ТОО «Sun Volt» '
        '(Койлыкская ГЭС-3, '
        'Бибаканская ГЭС-4)'
    )

    name10, quality10 = (
        explicit_station_name(
            org,
            "",
            10,
        )
    )

    name11, quality11 = (
        explicit_station_name(
            org,
            "",
            11,
        )
    )

    assert name10 != name11
    assert "строка реестра 10" in name10
    assert "строка реестра 11" in name11
    assert (
        quality10
        == "multi_hpp_organization_needs_disambiguation"
    )
    assert quality10 == quality11


def test_generation_keeps_source_column_and_unknown_unit():
    cells = extract_generation_cells({
        "Выработка за 3 квартал 2023 года ":
            6491.714,
    })

    assert len(cells) == 1

    cell = cells[0]

    assert cell["year"] == 2023
    assert cell["quarter"] == 3
    assert (
        cell["generation_value"]
        == 6491.714
    )
    assert (
        cell["generation_value_raw"]
        == "6491.714"
    )
    assert (
        cell["source_column"]
        == "Выработка за 3 квартал 2023 года"
    )
    assert cell["generation_unit"] is None
    assert (
        cell["unit_status"]
        == "UNSPECIFIED_IN_SOURCE"
    )


def test_display_quote_cleanup_preserves_semantics():
    value, notes = normalize_display_quotes(
        'ТОО «Коринская ГЭС"'
    )

    assert value == "ТОО «Коринская ГЭС»"
    assert notes


def test_single_explicit_hpp_label_stays_human_readable():
    name, quality = explicit_station_name(
        "ТОО «ГЭС Лепсы»",
        "",
        15,
    )

    assert name == "ГЭС Лепсы"
    assert "|" not in name
    assert quality == "explicit_organization_label"
