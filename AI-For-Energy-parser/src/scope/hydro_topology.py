from __future__ import annotations

from collections import defaultdict

from src.canonical.entity_registry import EntityRegistry
from src.canonical.relations import CanonicalRelation
from src.semantics.ids import relation_id
from src.semantics.predicates import (
    LOCATED_IN,
    LOCATED_ON,
    USES_RESERVOIR,
)
from src.semantics.store import SemanticStore
from src.scope.hydro_scope import is_target_region_name


def _upsert(
    relations: dict[str, CanonicalRelation],
    *,
    subject: str,
    predicate: str,
    object_: str,
    metadata: dict,
) -> int:
    rid = relation_id(
        subject_entity_id=subject,
        predicate=predicate,
        object_entity_id=object_,
    )
    if rid in relations:
        return 0

    relations[rid] = CanonicalRelation(
        relation_id=rid,
        subject_entity_id=subject,
        predicate=predicate,
        object_entity_id=object_,
        status="ACTIVE",
        metadata=metadata,
    )
    return 1


def enrich_hydro_topology() -> dict:
    registry = EntityRegistry()
    store = SemanticStore()

    entities = {e.entity_id: e for e in registry.all()}
    relations = {
        r.relation_id: r
        for r in store.load_relations()
    }

    by_subject = defaultdict(list)

    for relation in relations.values():
        by_subject[relation.subject_entity_id].append(relation)

    created = 0

    for plant in list(entities.values()):
        if plant.entity_type != "hydropower_plant":
            continue

        outgoing = by_subject.get(plant.entity_id, [])

        rivers = [
            r.object_entity_id
            for r in outgoing
            if (
                r.predicate == LOCATED_ON
                and entities.get(r.object_entity_id) is not None
                and entities[r.object_entity_id].entity_type == "river"
            )
        ]

        regions = [
            r.object_entity_id
            for r in outgoing
            if (
                r.predicate == LOCATED_IN
                and entities.get(r.object_entity_id) is not None
                and entities[r.object_entity_id].entity_type == "region"
                and is_target_region_name(
                    entities[r.object_entity_id].canonical_name
                )
            )
        ]

        reservoirs = [
            r.object_entity_id
            for r in outgoing
            if (
                r.predicate == USES_RESERVOIR
                and entities.get(r.object_entity_id) is not None
                and entities[r.object_entity_id].entity_type == "reservoir"
            )
        ]

        for region_id in regions:
            for river_id in rivers:
                created += _upsert(
                    relations,
                    subject=river_id,
                    predicate=LOCATED_IN,
                    object_=region_id,
                    metadata={
                        "semantic_family": "hydrology_geographic_closure",
                        "semantic_origin": "plant_river_region_source_closure",
                        "source_backed": True,
                    },
                )

            for reservoir_id in reservoirs:
                created += _upsert(
                    relations,
                    subject=reservoir_id,
                    predicate=LOCATED_IN,
                    object_=region_id,
                    metadata={
                        "semantic_family": "hydrology_geographic_closure",
                        "semantic_origin": "plant_reservoir_region_source_closure",
                        "source_backed": True,
                    },
                )

        for reservoir_id in reservoirs:
            for river_id in rivers:
                created += _upsert(
                    relations,
                    subject=reservoir_id,
                    predicate=LOCATED_ON,
                    object_=river_id,
                    metadata={
                        "semantic_family": "hydrology_topology_closure",
                        "semantic_origin": "plant_uses_reservoir_and_located_on_river",
                        "source_backed": True,
                    },
                )

    store.save(
        relations=list(relations.values()),
        assertions=store.load_assertions(),
        stats={
            "operation": "hydro_topology_enrichment_v14_5m",
            "relations_created": created,
        },
    )

    return {
        "relations_created": created,
        "relations_total": len(relations),
    }


if __name__ == "__main__":
    result = enrich_hydro_topology()
    for key, value in result.items():
        print(f"{key}: {value}")
