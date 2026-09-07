from src.dwh.ids import (
    alias_id,
    parameter_id,
    region_id,
    source_id,
)


def test_dwh_ids_are_stable():
    assert (
        source_id("Kazhydromet")
        == source_id("kazhydromet")
    )

    assert (
        region_id("Zhambyl")
        == region_id("zhambyl")
    )

    assert (
        parameter_id(
            "hydrology",
            "water_level",
        )
        == parameter_id(
            "Hydrology",
            "Water_Level",
        )
    )


def test_alias_id_allows_registry_level_null_asset():
    first = alias_id(
        entity_id="ent_1",
        normalized_alias="талас",
        asset_id=None,
    )

    second = alias_id(
        entity_id="ent_1",
        normalized_alias="талас",
        asset_id=None,
    )

    assert first == second
    assert first.startswith(
        "alias_"
    )


def test_asset_specific_alias_has_different_id():
    global_alias = alias_id(
        entity_id="ent_1",
        normalized_alias="талас",
        asset_id=None,
    )

    asset_alias = alias_id(
        entity_id="ent_1",
        normalized_alias="талас",
        asset_id="asset_1",
    )

    assert (
        global_alias
        != asset_alias
    )
