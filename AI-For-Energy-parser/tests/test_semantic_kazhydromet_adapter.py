from src.semantics.adapters.kazhydromet import (
    KazhydrometSemanticAdapter,
)


def test_river_station_decomposition():
    result = (
        KazhydrometSemanticAdapter()
        .decompose_entity(
            canonical_name=(
                "Аса өз.-Кұмсуат а."
            ),
            entity_type=(
                "hydrological_station"
            ),
            region="Zhambyl",
        )
    )

    assert result.matched is True

    assert (
        result.water_body
        .canonical_name
        == "Аса"
    )

    assert (
        result.water_body
        .entity_type
        == "river"
    )

    assert (
        result.place
        .canonical_name
        == "Кұмсуат"
    )

    assert (
        result.place
        .entity_type
        == "settlement"
    )


def test_lake_station_decomposition():
    result = (
        KazhydrometSemanticAdapter()
        .decompose_entity(
            canonical_name=(
                "Балкаш к.-Мынарал a."
            ),
            entity_type=(
                "hydrological_station"
            ),
            region="Zhambyl",
        )
    )

    assert result.matched is True
    assert (
        result.water_body
        .canonical_name
        == "Балкаш"
    )
    assert (
        result.water_body
        .entity_type
        == "lake"
    )
    assert (
        result.place
        .canonical_name
        == "Мынарал"
    )


def test_vague_location_is_not_invented_as_entity():
    result = (
        KazhydrometSemanticAdapter()
        .decompose_entity(
            canonical_name=(
                "Билікөл к.-демалыс орны"
            ),
            entity_type=(
                "hydrological_station"
            ),
            region="Zhambyl",
        )
    )

    assert result.matched is True
    assert result.place is None
    assert (
        result
        .unresolved_location_descriptor
        == "демалыс орны"
    )
