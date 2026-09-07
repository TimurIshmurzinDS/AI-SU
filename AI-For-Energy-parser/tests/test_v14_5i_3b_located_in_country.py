from src.canonical.entity_registry import EntityRegistry
from src.canonical.relations import CanonicalRelation
from src.semantics.human_hydro import (
    build_location_relations,
)
from src.semantics.predicates import LOCATED_IN


def test_kazakhstan_region_becomes_country_relation(tmp_path):
    registry = EntityRegistry(
        path=tmp_path / "entities.jsonl"
    )

    plant, _ = registry.get_or_create(
        raw_name="Шульбинская ГЭС",
        entity_type="hydropower_plant",
        region="Kazakhstan",
        asset_id="asset-kegoc",
        source_name="kegoc",
        evidence_ids=[],
        metadata_updates={
            "source_name": "kegoc",
            "source_url": "https://example.test/kegoc",
        },
    )

    relations: dict[str, CanonicalRelation] = {}

    created = build_location_relations(
        registry=registry,
        relations=relations,
    )

    assert created == 1

    relation = next(iter(relations.values()))
    assert relation.subject_entity_id == plant.entity_id
    assert relation.predicate == LOCATED_IN

    country = registry.entities[
        relation.object_entity_id
    ]

    assert country.entity_type == "country"
    assert country.canonical_name == "Kazakhstan"
    assert country.region is None


def test_unknown_region_does_not_create_location(tmp_path):
    registry = EntityRegistry(
        path=tmp_path / "entities.jsonl"
    )

    registry.get_or_create(
        raw_name="Some entity",
        entity_type="reservoir",
        region="unknown",
        asset_id="asset-x",
        source_name="test",
        evidence_ids=[],
    )

    relations: dict[str, CanonicalRelation] = {}

    created = build_location_relations(
        registry=registry,
        relations=relations,
    )

    assert created == 0
    assert relations == {}
