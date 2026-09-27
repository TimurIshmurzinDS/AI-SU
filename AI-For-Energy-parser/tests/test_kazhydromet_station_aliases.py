from src.canonical.kazhydromet_entity_aliases import kazhydromet_entity_identity


def resolve(name: str) -> str:
    return kazhydromet_entity_identity(
        source_name="kazhydromet",
        entity_type="hydrological_station",
        name=name,
    )


def test_reviewed_station_labels_resolve_to_hydropost_registry_names():
    assert resolve("р.Батарейка-д/о «Просвещенец»") == 'Батарейка - д. о. "Просвещенец"'
    assert resolve("Саркандский район р.Теректи-с.Шатырбай") == "Теректы - с. Шатырбай"
    assert resolve("Каратальский район р. Каратал–г. Уштобе") == "Каратал - г. Уштобе"
    assert resolve("вдхр.Капшагай-г.Капшагай") == "Вдхр. Капшагайское - г.Капшагай"


def test_station_aliases_are_source_scoped_and_exact():
    name = "Саркандский район р.Теректи-с.Шатырбай"
    assert kazhydromet_entity_identity(
        source_name="another-source",
        entity_type="hydrological_station",
        name=name,
    ) == name
    assert resolve("Саркандский район р.Теректи-другой пост") == "Саркандский район р.Теректи-другой пост"
