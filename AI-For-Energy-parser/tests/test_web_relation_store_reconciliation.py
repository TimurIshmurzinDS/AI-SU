from src.canonical.relations import (
    CanonicalAssertion,
    CanonicalRelation,
)
from src.web_relations.reconcile_store import (
    _merge,
)


def test_merge_preserves_primary_and_adds_secondary():
    primary = {
        "r1":
        CanonicalRelation(
            relation_id="r1",
            subject_entity_id="e1",
            predicate="OBSERVES",
            object_entity_id="e2",
        )
    }

    secondary = {
        "r2":
        CanonicalRelation(
            relation_id="r2",
            subject_entity_id="e3",
            predicate="DESCRIBES",
            object_entity_id="e4",
        )
    }

    merged, inserted, reused = _merge(
        primary,
        secondary,
        kind="relation",
    )

    assert len(merged) == 2
    assert inserted == 1
    assert reused == 0


def test_merge_reuses_identical_id_and_payload():
    relation = CanonicalRelation(
        relation_id="r1",
        subject_entity_id="e1",
        predicate="OBSERVES",
        object_entity_id="e2",
    )

    merged, inserted, reused = _merge(
        {"r1": relation},
        {"r1": relation},
        kind="relation",
    )

    assert len(merged) == 1
    assert inserted == 0
    assert reused == 1
