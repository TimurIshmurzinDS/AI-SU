from src.canonical.relations import (
    CanonicalAssertion,
    CanonicalRelation,
)
from src.web_relations.graph_projection import (
    ASSERTIONS_GRAPH,
    RELATIONS_GRAPH,
    WebRelationGraphProjector,
)


def test_relation_projection_contains_semantic_edge():
    relation = CanonicalRelation(
        relation_id="r1",
        subject_entity_id="e1",
        predicate="DESCRIBES",
        object_entity_id="e2",
        status="ACTIVE",
        metadata={
            "projection_source":
            "web_relations_v13_6b",
        },
    )

    nt = (
        WebRelationGraphProjector
        .build_relation_ntriples(
            [
                relation
            ]
        )
    )

    assert "DESCRIBES" in nt
    assert "entity/e1" in nt
    assert "entity/e2" in nt
    assert "relation/r1" in nt


def test_assertion_projection_preserves_provenance():
    assertion = CanonicalAssertion(
        assertion_id="a1",
        relation_id="r1",
        asset_id="asset1",
        source_name="gem-hydropower",
        evidence_ids=[
            "ev1",
        ],
        confidence=0.9,
        extraction_method="test",
        source_text="Hydropower evidence.",
        metadata={
            "projection_source":
            "web_relations_v13_6b",

            "source_url":
            "https://example.org",
        },
    )

    nt = (
        WebRelationGraphProjector
        .build_assertion_ntriples(
            [
                assertion
            ]
        )
    )

    assert "assertion/a1" in nt
    assert "relation/r1" in nt
    assert "asset/asset1" in nt
    assert "evidence/ev1" in nt
    assert "gem-hydropower" in nt
    assert "https://example.org" in nt


def test_web_graphs_are_dedicated():
    assert RELATIONS_GRAPH.endswith(
        "/web-relations"
    )

    assert ASSERTIONS_GRAPH.endswith(
        "/web-assertions"
    )

    assert RELATIONS_GRAPH != ASSERTIONS_GRAPH


def test_duplicate_semantic_edge_is_serialized_once_but_reification_is_kept():
    first = CanonicalRelation(
        relation_id="legacy", subject_entity_id="e1", predicate="DESCRIBES",
        object_entity_id="e2", status="ACTIVE", metadata={},
    )
    second = CanonicalRelation(
        relation_id="stable", subject_entity_id="e1", predicate="DESCRIBES",
        object_entity_id="e2", status="ACTIVE", metadata={},
    )

    lines = WebRelationGraphProjector.build_relation_ntriples([first, second]).splitlines()

    semantic_edge = "<https://aiforenergy.kz/resource/entity/e1> <https://aiforenergy.kz/ontology/DESCRIBES> <https://aiforenergy.kz/resource/entity/e2> ."
    assert lines.count(semantic_edge) == 1
    assert any("relation/legacy" in line for line in lines)
    assert any("relation/stable" in line for line in lines)
