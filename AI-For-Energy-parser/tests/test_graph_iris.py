from src.graph.iris import (
    assertion_iri,
    asset_iri,
    entity_iri,
    evidence_iri,
    relation_iri,
)


def test_graph_iris_are_stable():
    assert entity_iri(
        "ent_1"
    ) == entity_iri(
        "ent_1"
    )

    assert relation_iri(
        "rel_1"
    ).endswith(
        "/relation/rel_1"
    )

    assert assertion_iri(
        "assert_1"
    ).endswith(
        "/assertion/assert_1"
    )

    assert asset_iri(
        "asset_1"
    ).endswith(
        "/asset/asset_1"
    )

    assert evidence_iri(
        "evidence_1"
    ).endswith(
        "/evidence/evidence_1"
    )
