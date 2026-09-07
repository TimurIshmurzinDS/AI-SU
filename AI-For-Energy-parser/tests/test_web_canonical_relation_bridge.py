from src.canonical.relations import (
    CanonicalAssertion,
    CanonicalRelation,
)
from src.web_relations.canonical_bridge import (
    WebCanonicalRelationBridge,
    stable_assertion_id,
    stable_relation_id,
)
from src.web_relations.models import (
    RelationCandidate,
    RelationEvidence,
)


def candidate(
    status="VALIDATED",
):
    return RelationCandidate(
        relation_candidate_id="rc1",
        subject_entity_id="e1",
        subject_name="Dataset",
        subject_type="dataset",
        predicate="DESCRIBES",
        object_entity_id="e2",
        object_name="Sector",
        object_type="global_hydropower_sector",
        evidence=RelationEvidence(
            source_name="gem-hydropower",
            source_url="https://example.org/page",
            evidence_text="Hydropower tracker describes hydropower data.",
            canonical_fact_ids=["fact1"],
        ),
        confidence=0.9,
        status=status,
    )


def test_bridge_builds_official_canonical_models():
    item = candidate()

    relation = (
        WebCanonicalRelationBridge
        .build_relation(
            item
        )
    )

    assertion = (
        WebCanonicalRelationBridge
        .build_assertion(
            item,
            relation,
        )
    )

    assert isinstance(
        relation,
        CanonicalRelation,
    )

    assert isinstance(
        assertion,
        CanonicalAssertion,
    )

    assert relation.status == "ACTIVE"
    assert assertion.relation_id == relation.relation_id
    assert assertion.source_text


def test_ids_are_deterministic():
    item = candidate()

    first = stable_relation_id(
        item
    )

    second = stable_relation_id(
        item
    )

    assert first == second

    relation = (
        WebCanonicalRelationBridge
        .build_relation(
            item
        )
    )

    assert (
        stable_assertion_id(
            relation_id=relation.relation_id,
            candidate=item,
        )
        == stable_assertion_id(
            relation_id=relation.relation_id,
            candidate=item,
        )
    )
