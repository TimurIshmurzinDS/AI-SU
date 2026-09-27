from types import SimpleNamespace

from src.graph import vocab
from src.graph.projector import GraphProjector
from src.semantics.human_hydro import (
    is_human_semantic_entity,
    select_human_semantic_entity_ids,
)


def entity(
    entity_id,
    entity_type,
    canonical_name,
    aliases=None,
    region=None,
    metadata=None,
):
    return SimpleNamespace(
        entity_id=entity_id,
        entity_type=entity_type,
        canonical_name=canonical_name,
        aliases=aliases or [],
        region=region,
        metadata=metadata or {},
    )


def test_hyphen_inside_name_is_not_station_separator():
    fake_station = entity(
        "s1",
        "hydrological_station",
        "Теріс-Ащыбұлақ (Жамбыл обл.)",
    )
    assert is_human_semantic_entity(
        fake_station
    ) is False


def test_bilingual_alias_owner_hides_standalone_duplicate():
    bilingual = entity(
        "canonical",
        "reservoir",
        "Қапшағай су қоймасы",
        aliases=[
            "Капшагайское водохранилище"
        ],
    )

    duplicate = entity(
        "duplicate",
        "reservoir",
        "Капшагайское водохранилище",
    )

    selected = (
        select_human_semantic_entity_ids(
            [bilingual, duplicate]
        )
    )

    assert "canonical" in selected
    assert "duplicate" not in selected


def test_official_posts_with_shared_waterbody_alias_are_both_retained():
    first = entity(
        "station-14902", "hydrological_station", "Lake - site A",
        aliases=["Lake"], metadata={"post_code": 14902},
    )
    second = entity(
        "station-14903", "hydrological_station", "Lake - site B",
        aliases=["Lake"], metadata={"post_code": 14903},
    )

    selected = select_human_semantic_entity_ids([first, second])

    assert selected == {"station-14902", "station-14903"}


def test_official_registry_water_object_survives_alias_deduplication():
    reference = entity(
        "reference", "river", "Aksu",
        aliases=["Aksu River"], metadata={"reference_layer_only": True},
    )
    official = entity(
        "official", "river", "Aksu River",
        metadata={
            "scope_status": "IN_SCOPE",
            "semantic_origin": "hydropost_registry_water_object",
            "water_object_code": "W-001",
        },
    )

    selected = select_human_semantic_entity_ids([reference, official])

    assert "official" in selected


def test_lowercase_official_registry_station_is_not_treated_as_ocr_garbage():
    station = entity(
        "station-14902", "hydrological_station", "оз.Балхаш - site",
        metadata={"post_code": 14902, "source_type": "hydroposts-ibb"},
    )

    assert is_human_semantic_entity(station) is True


def test_known_ocr_typo_is_hidden():
    typo = entity(
        "typo",
        "reservoir",
        "Капшагайекое водохранилище",
    )

    assert "typo" not in (
        select_human_semantic_entity_ids(
            [typo]
        )
    )


def test_projected_entity_has_human_properties_only():
    projector = GraphProjector(
        entity_registry=SimpleNamespace(),
        semantic_store=SimpleNamespace(),
    )

    triples = set()

    item = entity(
        "hpp1",
        "hydropower_plant",
        "Шульбинская ГЭС",
        region="unknown",
    )

    projector._project_entity(
        triples,
        item,
    )

    joined = "\n".join(triples)

    assert vocab.ENTITY_ID not in joined
    assert vocab.ENTITY_STATUS not in joined
    assert vocab.ENTITY_TYPE not in joined
    assert vocab.REGION_NAME not in joined
    assert vocab.CANONICAL_ENTITY not in joined

    assert (
        vocab.ENTITY_CLASS_BY_TYPE[
            "hydropower_plant"
        ]
        in joined
    )

    assert "Шульбинская ГЭС" in joined
