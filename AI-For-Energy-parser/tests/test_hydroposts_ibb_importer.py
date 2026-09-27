from src.dwh.hydroposts_ibb import (
    _coordinate,
    _month,
    _split_river_station_descriptor,
    _water_entity_type,
    _water_name_key,
)


def test_combined_river_station_descriptor_is_split_without_fuzzy_matching():
    assert _split_river_station_descriptor("р. Коргас – в 11 км выше с. Баскуншы") == (
        "Коргас",
        "в 11 км выше с. Баскуншы",
    )
    assert _split_river_station_descriptor("Коргас") == (None, None)


def test_lake_station_descriptor_is_split_from_explicit_registry_label():
    assert _split_river_station_descriptor("оз. Сасыкколь – с. Сагат") == (
        "Сасыкколь",
        "с. Сагат",
    )


def test_coordinate_supports_decimal_and_dd_mm_ss_notation():
    assert _coordinate("43.4000") == 43.4
    assert round(_coordinate("48.10 02"), 6) == 48.167222
    assert round(_coordinate("78.39 50"), 6) == 78.663889


def test_month_is_projected_to_month_end():
    start, end, observation = _month("2022-02")
    assert start.isoformat() == "2022-02-01"
    assert end.isoformat() == "2022-02-28"
    assert observation == end


def test_water_object_identity_uses_explicit_names_not_coordinates():
    assert _water_name_key("оз. Балхаш") == _water_name_key("Балхаш lake")
    assert _water_name_key("Иле") == _water_name_key("Или River")
    assert _water_name_key("вдхр. Капчагайское") == _water_name_key(
        "Капшагайское водохранилище"
    )
    assert _water_entity_type("оз. Балхаш", "lake_or_reservoir") == "lake"
    assert _water_entity_type("вдхр. Капчагайское", "lake_or_reservoir") == "reservoir"
    assert _water_entity_type("Иле", "river_or_canal") == "river"
