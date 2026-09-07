import json

from src.canonical.entity_registry import (
    EntityRegistry,
)
from src.canonical.relations import (
    CanonicalRelation,
)
from src.graph.projector import (
    GraphProjector,
)
from src.semantics.observation_summary import (
    build_observation_summaries,
)
from src.semantics.predicates import (
    FOR_PARAMETER,
    HAS_OBSERVATION_SUMMARY,
)


def test_observation_summary_from_canonical_facts(
    tmp_path,
):
    registry = EntityRegistry(
        path=tmp_path / "entities.jsonl"
    )

    reservoir, _ = registry.get_or_create(
        raw_name="Шүлбі су қоймасы",
        entity_type="reservoir",
        region=None,
        asset_id="a1",
        source_name="kazhydromet",
        evidence_ids=[],
    )

    root = (
        tmp_path
        / "canonical"
        / "assets"
        / "asset-1"
    )
    root.mkdir(
        parents=True
    )

    rows = [
        {
            "canonical_fact_id": "f1",
            "entity_id":
                reservoir.entity_id,
            "domain": "reservoir",
            "parameter": "inflow",
            "value": 100,
            "unit": "m3/s",
            "observation_date":
                "2026-01-01",
        },
        {
            "canonical_fact_id": "f2",
            "entity_id":
                reservoir.entity_id,
            "domain": "reservoir",
            "parameter": "inflow",
            "value": 120,
            "unit": "m3/s",
            "observation_date":
                "2026-01-02",
        },
    ]

    path = root / "canonical_facts.jsonl"
    path.write_text(
        "\n".join(
            json.dumps(
                row,
                ensure_ascii=False,
            )
            for row in rows
        )
        + "\n",
        encoding="utf-8",
    )

    relations: dict[
        str,
        CanonicalRelation,
    ] = {}

    stats = build_observation_summaries(
        registry=registry,
        relations=relations,
        canonical_assets_root=(
            tmp_path
            / "canonical"
            / "assets"
        ),
    )

    assert stats[
        "summary_groups"
    ] == 1

    predicates = {
        relation.predicate
        for relation
        in relations.values()
    }

    assert HAS_OBSERVATION_SUMMARY in predicates
    assert FOR_PARAMETER in predicates

    summaries = [
        entity
        for entity
        in registry.all()
        if entity.entity_type
        == "observation_summary"
    ]

    assert len(summaries) == 1
    assert (
        summaries[0]
        .metadata[
            "observation_count"
        ]
        == 2
    )
    assert (
        summaries[0]
        .metadata[
            "first_observation_date"
        ]
        == "2026-01-01"
    )
    assert (
        summaries[0]
        .metadata[
            "last_observation_date"
        ]
        == "2026-01-02"
    )


def test_projector_no_longer_emits_region_name():
    registry = EntityRegistry(
        path="__does_not_matter__.jsonl"
    )

    entity, _ = registry.get_or_create(
        raw_name="Test HPP",
        entity_type="hydropower_plant",
        region="Kazakhstan",
        asset_id="a",
        source_name="test",
        evidence_ids=[],
    )

    projector = GraphProjector(
        entity_registry=registry,
        semantic_store=type(
            "DummyStore",
            (),
            {},
        )(),
    )

    triples = set()
    projector._project_entity(
        triples,
        entity,
    )

    joined = "\n".join(
        triples
    )

    assert "regionName" not in joined
    assert "Test HPP" in joined
