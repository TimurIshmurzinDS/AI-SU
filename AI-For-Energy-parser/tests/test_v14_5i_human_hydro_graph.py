from types import SimpleNamespace

from src.canonical.relations import CanonicalRelation
from src.semantics.human_hydro import (
    build_hpp_reservoir_relations,
    is_human_semantic_entity,
)
from src.semantics.predicates import USES_RESERVOIR


def entity(
    entity_id,
    entity_type,
    canonical_name,
    aliases=None,
    metadata=None,
):
    return SimpleNamespace(
        entity_id=entity_id,
        entity_type=entity_type,
        canonical_name=canonical_name,
        aliases=aliases or [],
        metadata=metadata or {},
    )


def test_filters_historic_ocr_reservoir_noise():
    bad = entity(
        "bad",
        "reservoir",
        "1 Бұқтырма су қоймасы",
    )
    good = entity(
        "good",
        "reservoir",
        "Бұқтырма су қоймасы",
        aliases=["Бухтарминское водохранилище"],
    )

    assert is_human_semantic_entity(bad) is False
    assert is_human_semantic_entity(good) is True


def test_filters_explicit_foreign_entity_from_human_graph():
    foreign = entity(
        "foreign",
        "hydrological_station",
        "Ириклинское (Россия)",
    )
    assert is_human_semantic_entity(foreign) is False


def test_builds_hpp_to_reservoir_relation_from_existing_aliases():
    plant = entity(
        "hpp",
        "hydropower_plant",
        "Шульбинская ГЭС",
    )
    reservoir = entity(
        "res",
        "reservoir",
        "Шүлбі су қоймасы",
        aliases=["Шульбинское водохранилище"],
    )

    relations: dict[str, CanonicalRelation] = {}

    created = build_hpp_reservoir_relations(
        entities=[plant, reservoir],
        relations=relations,
    )

    assert created == 1
    relation = next(iter(relations.values()))
    assert relation.subject_entity_id == "hpp"
    assert relation.object_entity_id == "res"
    assert relation.predicate == USES_RESERVOIR
