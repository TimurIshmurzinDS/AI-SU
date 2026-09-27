from src.canonical.kazhydromet_entity_aliases import (
    kazhydromet_entity_identity,
)


def test_kazhydromet_bilingual_reservoir_aliases():
    pairs = {
        "Бұқтырма су қоймасы": "Бұқтырма су қоймасы",
        "Бухтарминское водохранилище": "Бұқтырма су қоймасы",
        "Шүлбі су қоймасы": "Шүлбі су қоймасы",
        "Шульбинское водохранилище": "Шүлбі су қоймасы",
        "Шардара су қоймасы": "Шардара су қоймасы",
        "Шардаринское водохранилище": "Шардара су қоймасы",
        "Қапшағай су қоймасы": "Қапшағай су қоймасы",
        "Капшагайское водохранилище": "Қапшағай су қоймасы",
    }

    for raw, expected in pairs.items():
        assert (
            kazhydromet_entity_identity(
                source_name="kazhydromet",
                entity_type="reservoir",
                name=raw,
            )
            == expected
        )


def test_other_sources_are_untouched():
    raw = "Бухтарминское водохранилище"

    assert (
        kazhydromet_entity_identity(
            source_name="other-source",
            entity_type="reservoir",
            name=raw,
        )
        == raw
    )


def test_other_entity_types_are_untouched():
    raw = "Бухтарминское водохранилище"

    assert (
        kazhydromet_entity_identity(
            source_name="kazhydromet",
            entity_type="hydrological_station",
            name=raw,
        )
        == raw
    )


def test_unknown_kazhydromet_reservoir_is_untouched():
    raw = "Неизвестное водохранилище"

    assert (
        kazhydromet_entity_identity(
            source_name="kazhydromet",
            entity_type="reservoir",
            name=raw,
        )
        == raw
    )


def test_storage_comparison_labels_resolve_only_reviewed_basin_reservoirs():
    assert kazhydromet_entity_identity(
        source_name="kazhydromet",
        entity_type="reservoir",
        name="Капшагайское (Алматин. обл.)",
    ) == "Қапшағай су қоймасы"
    assert kazhydromet_entity_identity(
        source_name="kazhydromet",
        entity_type="reservoir",
        name="Бартогайское (Алматин. обл.)",
    ) == "Bartogay Reservoir"
    assert kazhydromet_entity_identity(
        source_name="kazhydromet",
        entity_type="reservoir",
        name="Куртинское (Алматин. обл.)",
    ) == "Куртинское (Алматин. обл.)"
